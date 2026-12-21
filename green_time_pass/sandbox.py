"""Isolated simulation. No external network, credentials, or payment provider."""

import csv
import io
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Literal

import segno
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import domain as d
from . import operations as op

ROOT = Path(__file__).parent
DB = ROOT / "sandbox.sqlite"
DATE = "2027-01-08"
app = FastAPI(title="GreenBridge · Sandbox")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


class Action(op.Model):
    version: str
    event: Literal[
        "reset",
        "example",
        "withdraw",
        "restore",
        "reserve",
        "cancel",
        "noon",
        "decline",
        "pay",
        "enter",
        "expire",
        "close",
        "report",
        "missing",
    ]
    room: str = ""
    size: Literal[1, 2] = 1
    code: str = ""


def clock(hhmm):
    return datetime.fromisoformat(f"{DATE}T{hhmm}+09:00")


def message(day, room, text):
    day["messages"].append({"time": day["time"], "room": room, "text": text})


def forecast(day):
    op.energy(
        day,
        op.Energy(
            source="Jeju Grid · SIM",
            start=12,
            end=14,
            expires=clock("11:00"),
            spare_kw=30,
            tank_kwh=80,
            demand_kwh=70,
            approved_kwh=60,
        ),
        clock(day["time"]),
    )


def initialize(db):
    # Build a new day in the same transaction as its replacement.
    db.execute("DELETE FROM days WHERE date=?", (DATE,))
    day = op.load(db, DATE, clock("08:00"))
    day.update(messages=[], payments=[], revision=secrets.token_hex(12))
    forecast(day)
    op.capacity(
        day,
        op.Capacity(pool=40, existing=10, held=6, lockers=24, bags=24, manager=True),
    )
    op.roster(
        day,
        op.Roster(
            rooms=[
                op.Room(
                    room=str(i), included=i in (151, 152), purchased=i in (153, 154)
                )
                for i in range(101, 155)
            ]
        ),
    )
    d.advance(day, "09:00")
    for room, price in day["prices"].items():
        message(
            day,
            room,
            f"Vé hồ bơi 12:00–14:00 · {price:,} ₩/khách. Đặt trước 10:30, vào trước 12:15.",
        )
    return day


def reserve(day, room, size):
    d.reserve(day, room, size)
    message(
        day, room, f"Đã giữ chỗ cho {size} khách. Xuất trình QR và thanh toán tại hồ."
    )


def process(day, n, action, code=""):
    ticket = day["tickets"][n - 1]
    room = ticket["room"]
    if action == "enter":
        op.desk(day, op.Desk(number=n, action="enter", code=code))
        message(day, room, "Đã nhận vé. Chúc bạn có thời gian thư giãn tại hồ.")
        return
    ref = "SIM-" + secrets.token_hex(5).upper()
    total = ticket["size"] * ticket["price"]
    if action == "decline":
        d.require(
            ticket["status"] == "reserved" and day["time"] == "12:00",
            "Chưa thể thanh toán.",
        )
        message(day, room, "Thẻ bị từ chối. Chưa trừ tiền, vui lòng thử lại.")
    else:
        op.desk(day, op.Desk(number=n, action=action, reference=ref))
        label = "Đã thu" if action == "pay" else "Đã hoàn"
        message(day, room, f"{label} {total:,} ₩ · {ref}")
    day["payments"].append(
        {
            "time": day["time"],
            "room": room,
            "ref": ref,
            "action": action,
            "amount": {"decline": 0, "pay": total, "refund": -total}[action],
        }
    )


def finish(day, missing=False):
    d.require(day["time"] >= "12:00", "Chưa tới giờ vận hành.")
    d.advance(day, "22:00")
    moved = 0 if day["review"] or day["closed"] else 46
    day["readings"] = op.Readings(
        extra=40000,
        variable=8000,
        midday=40 + moved,
        evening=None if missing else 80 - moved,
        base_midday=40,
        base_evening=80,
        total=312,
    ).model_dump()


def example(day):
    for price, count in ((28000, 12), (40000, 5)):
        rooms = [r for r, p in day["prices"].items() if p == price]
        for room in rooms[:count]:
            reserve(day, room, 1)
    d.advance(day, "12:00")
    for n, t in enumerate(day["tickets"], 1):
        process(day, n, "pay")
        process(day, n, "enter", t["code"])
    finish(day)


def apply(day, body):
    event, room = body.event, body.room
    if event == "close":
        d.require(day["time"] < "22:00", "Đã kết ngày.")
        op.close(day)
        for n, t in enumerate(day["tickets"], 1):
            if t["room"] in day["notices"] and t["status"] != "expired":
                message(
                    day,
                    t["room"],
                    "Hồ đóng khẩn cấp. Vé đã hủy, tiền đã thu sẽ được hoàn đầy đủ.",
                )
                op.desk(day, op.Desk(number=n, action="notify"))
            if t["status"] == "refund_due":
                process(day, n, "refund")
    elif event in ("withdraw", "restore"):
        d.require(not day["closed"] and day["time"] == "09:00", "Đã qua giờ dự báo.")
        if event == "restore":
            forecast(day)
        else:
            day["settings"]["signal"] = "withdrawn"
            day["review"] = True
    elif event in ("noon", "expire"):
        d.advance(day, "12:00" if event == "noon" else "12:15")
    elif event in ("report", "missing"):
        finish(day, event == "missing")
    elif event == "reserve":
        reserve(day, room, body.size)
    else:
        n = next(
            (
                i
                for i in range(len(day["tickets"]), 0, -1)
                if day["tickets"][i - 1]["room"] == room
            ),
            None,
        )
        d.require(n, "Chưa có vé.")
        if event == "cancel":
            d.ticket_action(day, day["tickets"][n - 1]["code"], "cancel")
            message(day, room, "Đã hủy đặt chỗ và trả suất về hệ thống.")
        else:
            process(day, n, event, body.code)


def snapshot(day):
    s = op.state(day)
    s.pop("links")
    m = s["readings"]
    s["profit"] = None
    if m:

        def contribution(price):
            return sum(
                t["size"] * ((price if t["status"] == "used" else 0) - m["variable"])
                for t in s["tickets"]
                if t["entered"] and t["price"] == price
            )

        s["profit"] = contribution(28000) - contribution(40000) - m["extra"]
    return s


def transact(body=None):
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS days(date TEXT PRIMARY KEY,data TEXT)")
        row = db.execute("SELECT data FROM days WHERE date=?", (DATE,)).fetchone()
        day = json.loads(row[0]) if row else initialize(db)
        if body:
            d.require(
                body.version == day["revision"],
                "Phiên đã thay đổi. Tải lại trang để tiếp tục.",
            )
            if body.event in ("reset", "example"):
                day = initialize(db)
                if body.event == "example":
                    example(day)
            else:
                apply(day, body)
            day["revision"] = secrets.token_hex(12)
        if body or not row:
            db.execute(
                "INSERT OR REPLACE INTO days VALUES(?,?)", (DATE, json.dumps(day))
            )
        return snapshot(day)


@app.middleware("http")
async def local(request: Request, call_next):
    if request.method == "POST" and request.headers.get("X-Sandbox") != "1":
        return JSONResponse({"detail": "Thiếu tiêu đề mô phỏng."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/api/state")
def state():
    return transact()


@app.post("/api/action")
def action(body: Action):
    try:
        return transact(body)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, 409)


@app.get("/api/qr/{code}")
def qr(code: str):
    if not any(
        t["code"] == code and t["status"] in ("paid", "reserved")
        for t in state()["tickets"]
    ):
        return Response(status_code=404)
    buf = io.BytesIO()
    segno.make_qr(code).save(buf, kind="png", scale=6)
    return Response(buf.getvalue(), media_type="image/png")


@app.get("/api/report.csv")
def report():
    s = state()
    out = io.StringIO()
    w = csv.writer(out)
    keys = ["admissions", "revenue", "refunds", "shift", "profit"]
    w.writerow(["SIMULATION", "date", "planned_kwh", *keys])
    w.writerow(["SIM", DATE, s["settings"]["approved_kwh"], *[s[k] for k in keys]])
    w.writerow(["time", "room", "ref", "action", "amount_krw"])
    for payment in s["payments"]:
        w.writerow(list(payment.values()))
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=greenbridge-simulation.csv"
        },
    )


@app.get("/base.css")
def base():
    return FileResponse(ROOT / "static/style.css")


app.mount("/", StaticFiles(directory=ROOT / "lab", html=True))
