import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    signal: Literal["active", "withdrawn", "expired"] = "active"
    spare_kw: float = Field(30, ge=0)
    tank_kwh: float = Field(80, ge=0)
    demand_kwh: float = Field(70, ge=0)
    approved_kwh: float = Field(0, ge=0)
    manager: bool = False
    pool: int = Field(40, ge=0)
    existing: int = Field(10, ge=0)
    held: int = Field(6, ge=0)
    lockers: int = Field(24, ge=0)
    bags: int = Field(24, ge=0)

    def limit(self):
        return min(2 * min(40, self.spare_kw), self.tank_kwh, self.demand_kwh)

    def capacity(self):
        return max(
            0, min(24, self.pool - self.existing - self.held, self.lockers, self.bags)
        )


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot(day):
    cfg = Settings(**day["settings"])
    active = [t for t in day["tickets"] if t["status"] in ("reserved", "paid", "used")]
    used = [t for t in day["tickets"] if t["entered"]]
    left = {
        price: max(
            0,
            cfg.capacity() // 2 - sum(t["size"] for t in active if t["price"] == price),
        )
        for price in (28000, 40000)
    }
    reasons = []
    if day["closed"]:
        reasons.append("Hồ bơi đóng. Hoàn toàn bộ tiền đã thu trong mô phỏng.")
    if cfg.signal != "active" or day["review"]:
        reasons.append("Tạm dừng bán. Kỹ thuật cần rà soát lại lịch gia nhiệt.")
    if not cfg.approved_kwh or not cfg.manager:
        reasons.append("Cần duyệt kế hoạch điện và xác nhận của quản lý.")
    if not "09:00" <= day["time"] <= "10:30":
        reasons.append("Ngoài giờ đặt vé 09:00 – 10:30.")
    if not sum(left.values()):
        reasons.append("Đã hết chỗ.")
    return dict(
        **day,
        limit=cfg.limit(),
        capacity=cfg.capacity(),
        left=left,
        reasons=reasons,
        admissions=sum(t["size"] for t in used),
        revenue=sum(
            t["size"] * t["price"]
            for t in day["tickets"]
            if t["status"] in ("used", "paid", "paid_expired")
        ),
        refunds=sum(
            t["size"] * t["price"] for t in day["tickets"] if t["status"] == "refunded"
        ),
    )


def reserve(day, room, size):
    state = snapshot(day)
    require(not state["reasons"], "Chưa mở bán hoặc đã hết chỗ.")
    require(room in day["prices"], "Phòng không thuộc danh sách đủ điều kiện.")
    require(size in (1, 2), "Mỗi phòng tối đa hai khách.")
    require(
        not any(
            t["room"] == room and t["status"] != "cancelled" for t in day["tickets"]
        ),
        "Phòng đã có vé.",
    )
    price = day["prices"][room]
    require(state["left"][price] >= size, "Nhóm giá này không còn đủ chỗ.")
    day["tickets"].append(
        dict(
            room=room,
            size=size,
            price=price,
            code=secrets.token_hex(12),
            status="reserved",
            entered=None,
        )
    )


def advance(day, time):
    require(time >= day["time"], "Đồng hồ chỉ chạy tới.")
    day["time"] = time
    if time >= "12:15":
        for ticket in day["tickets"]:
            if ticket["status"] == "reserved":
                ticket["status"] = "expired"
            elif ticket["status"] == "paid":
                ticket["status"] = "paid_expired"


def ticket_action(day, code, action):
    ticket = next((t for t in day["tickets"] if t["code"] == code), None)
    require(ticket and not day["closed"], "Mã không hợp lệ hoặc hồ bơi đã đóng.")
    status = ticket["status"]
    if action == "cancel":
        require(status == "reserved", "Chỉ hủy được vé chưa thanh toán.")
        ticket["status"] = "cancelled"
    elif action == "pay":
        require(
            status == "reserved" and "12:00" <= day["time"] < "12:15",
            "Thu tiền tại hồ từ 12:00 đến trước 12:15 cho vé còn hạn.",
        )
        ticket["status"] = "paid"
    else:
        require(
            action == "enter" and status == "paid" and "12:00" <= day["time"] < "14:00",
            "Cần vé đã thanh toán, chưa sử dụng và trong giờ mở cửa.",
        )
        ticket.update(status="used", entered=day["time"])
