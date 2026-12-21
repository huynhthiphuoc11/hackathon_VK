import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import domain as d
from .storage import audit

KST = timezone(timedelta(hours=9))


def now():
    return datetime.now(KST)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Energy(Model):
    source: str = Field(min_length=1, max_length=120)
    start: int = Field(ge=0, le=23)
    end: int = Field(ge=1, le=24)
    expires: datetime
    spare_kw: float = Field(ge=0)
    tank_kwh: float = Field(ge=0)
    demand_kwh: float = Field(ge=0)
    approved_kwh: float = Field(ge=0)


class Capacity(Model):
    pool: int = Field(ge=0, le=10000)
    existing: int = Field(ge=0, le=10000)
    held: int = Field(ge=0, le=10000)
    lockers: int = Field(ge=0, le=10000)
    bags: int = Field(ge=0, le=10000)
    manager: bool


class Readings(Model):
    extra: int = Field(ge=0)
    variable: int = Field(ge=0)
    midday: float | None = Field(None, ge=0)
    evening: float | None = Field(None, ge=0)
    base_midday: float | None = Field(None, ge=0)
    base_evening: float | None = Field(None, ge=0)
    total: float | None = Field(None, ge=0)


class Room(Model):
    room: str = Field(pattern=r"^[A-Za-z0-9]{1,12}$")
    included: bool = False
    purchased: bool = False


class Roster(Model):
    rooms: list[Room] = Field(min_length=1, max_length=2000)


class Desk(Model):
    action: Literal["pay", "enter", "refund", "notify"]
    reference: str = Field(default="", max_length=80)
    code: str = Field(default="", max_length=80)
    number: int = Field(ge=1)


def load(db, key, clock=None):
    clock = clock or now()
    row = db.execute("SELECT data FROM days WHERE date=?", (key,)).fetchone()
    day = (
        json.loads(row[0])
        if row
        else {
            "date": key,
            "closed": False,
            "prices": {},
            "tickets": [],
            "review": False,
            "links": {},
            "energy": None,
            "settings": d.Settings(
                signal="expired",
                pool=0,
                held=0,
                existing=0,
                lockers=0,
                bags=0,
                spare_kw=0,
                tank_kwh=0,
                demand_kwh=0,
            ).model_dump(),
            "readings": None,
            "version": 0,
            "responses": {},
            "notices": [],
        }
    )
    day["time"] = "00:00"
    local = clock.date().isoformat()
    day["today"] = local
    d.advance(
        day,
        clock.strftime("%H:%M")
        if local == key
        else ("23:59" if key < local else "00:00"),
    )
    if (
        day["energy"]
        and day["settings"]["signal"] == "active"
        and datetime.fromisoformat(day["energy"]["expires"]) <= clock
    ):
        day["settings"]["signal"] = "expired"
        day["review"] = True
    return day


def save(db, day, actor, event, detail=""):
    day["version"] += 1
    db.execute(
        "INSERT OR REPLACE INTO days VALUES(?,?)", (day["date"], json.dumps(day))
    )
    audit(db, actor, day["date"], event, detail)


def state(day):
    s = d.snapshot(day)
    if day["closed"]:
        s["reasons"][0] = "Hồ đã đóng. Liên hệ lễ tân để được hỗ trợ hoàn tiền."
    if not day["prices"]:
        s["reasons"].append("Chưa nhập danh sách phòng đủ điều kiện.")
    if day["date"] != day["today"]:
        s["reasons"].append("Chỉ nhận đặt vé trong ngày sử dụng.")
    if day["energy"]:
        s["limit"] = day["energy"]["limit"]
    s["refund_due"] = sum(
        t["size"] * t["price"] for t in day["tickets"] if t["status"] == "refund_due"
    )
    s["revenue"] += s["refund_due"]
    s["shift"] = None
    m = day["readings"]
    if m and all(
        m[k] is not None for k in ("midday", "evening", "base_midday", "base_evening")
    ):
        s["shift"] = max(
            0, min(m["midday"] - m["base_midday"], m["base_evening"] - m["evening"])
        )
    return s


def prepare(day):
    d.require(
        not day["closed"] and day["date"] >= day["today"] and day["time"] < "12:00",
        "Chỉ chuẩn bị trước 12:00 và khi hồ chưa đóng.",
    )


def energy(day, body, clock=None):
    prepare(day)
    clock = clock or now()
    expiry = body.expires
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=KST)
    d.require(
        expiry > clock and expiry.astimezone(KST).date().isoformat() == day["date"],
        "Hạn tín hiệu phải ở tương lai và thuộc ngày vận hành (KST).",
    )
    hours = max(0, min(14, body.end) - max(12, body.start))
    limit = min(hours * min(40, body.spare_kw), body.tank_kwh, body.demand_kwh)
    d.require(
        hours and body.approved_kwh <= limit and body.source.strip(),
        f"Kiểm tra nguồn, giờ giao với 12–14h và giới hạn {limit:g} kWh.",
    )
    day["energy"] = {
        "source": body.source,
        "start": body.start,
        "end": body.end,
        "limit": limit,
        "expires": expiry.isoformat(),
        "updated": clock.isoformat(timespec="minutes"),
    }
    day["settings"].update(
        body.model_dump(exclude={"source", "start", "end", "expires"}), signal="active"
    )
    day["review"] = False


def capacity(day, body):
    prepare(day)
    cfg = d.Settings(**{**day["settings"], **body.model_dump()})
    active = [t for t in day["tickets"] if t["status"] != "cancelled"]
    for price in (28000, 40000):
        if sum(t["size"] for t in active if t["price"] == price) > cfg.capacity() // 2:
            cfg.manager = False
    day["settings"] = cfg.model_dump()


def roster(day, body):
    prepare(day)
    d.require(not day["prices"], "Đã phân nhóm. Không thể bốc lại trong ngày.")
    rooms = [r.room.upper() for r in body.rooms if not r.included and not r.purchased]
    d.require(
        len({r.room.upper() for r in body.rooms}) == len(body.rooms) and rooms,
        "Trùng phòng hoặc không có phòng hợp lệ.",
    )
    secrets.SystemRandom().shuffle(rooms)
    for i, room in enumerate(rooms):
        day["prices"][room] = 28000 if i % 2 == 0 else 40000
        day["links"][room] = secrets.token_urlsafe(32)


def desk(day, body):
    d.require(body.number <= len(day["tickets"]), "Không tìm thấy vé.")
    t = day["tickets"][body.number - 1]
    action = body.action
    if action == "notify":
        d.require(t["room"] in day["notices"], "Không có thông báo chờ gửi.")
        day["notices"].remove(t["room"])
        return
    if action in ("pay", "refund"):
        ref = body.reference.strip()
        d.require(
            ref
            and not any(ref in (r.get("pay"), r.get("refund")) for r in day["tickets"]),
            "Cần mã biên nhận mới của giao dịch đã thực hiện.",
        )
        t[action] = ref
    if action == "refund":
        d.require(t["status"] == "refund_due", "Vé không chờ hoàn tiền.")
        t["status"] = "refunded"
    else:
        d.require(day["date"] == day["today"], "Sai ngày sử dụng.")
        if action == "enter":
            d.require(
                secrets.compare_digest(body.code.encode(), t["code"].encode()),
                "Sai QR.",
            )
            d.require(
                state(day)["admissions"] + t["size"]
                <= d.Settings(**day["settings"]).capacity(),
                "Vượt sức chứa. Liên hệ quản lý.",
            )
        d.ticket_action(day, t["code"], action)


def close(day):
    d.require(not day["closed"], "Hồ đã đóng.")
    day["closed"] = True
    for t in day["tickets"]:
        if t["status"] in ("paid", "used", "paid_expired", "reserved"):
            day["notices"].append(t["room"])
            t["status"] = "cancelled" if t["status"] == "reserved" else "refund_due"
