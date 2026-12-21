import base64
import csv
import io
import os
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

import segno
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import domain as d
from . import operations as op
from . import storage as store

ROOT = Path(__file__).parent


@asynccontextmanager
async def lifespan(app):
    store.init()
    yield


app = FastAPI(
    title="GreenBridge Operations", lifespan=lifespan, docs_url=None, redoc_url=None
)
public_host = os.getenv("PASS_HOST", "").strip().lower()
local_hosts = ["localhost", "127.0.0.1"]
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=local_hosts + ([public_host] if public_host else []),
)
app.include_router(store.router, prefix="/api")


@app.middleware("http")
async def headers(request, call_next):
    if request.url.hostname not in local_hosts and (
        request.url.scheme != "https" or request.url.path == "/api/setup"
    ):
        return JSONResponse(
            {"detail": "Chỉ khởi tạo nội bộ. Truy cập từ xa cần HTTPS."}, 403
        )
    if request.method == "POST" and request.headers.get("X-Pass") != "1":
        return JSONResponse({"detail": "Yêu cầu không hợp lệ."}, 403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    fields = ", ".join(str(error["loc"][-1]) for error in exc.errors() if error["loc"])
    return JSONResponse({"detail": "Kiểm tra dữ liệu nhập ở trường " + fields}, 422)


@app.exception_handler(ValueError)
async def conflict(request, exc):
    return JSONResponse({"detail": str(exc)}, 409)


@app.get("/api/today")
def today():
    return op.now().date()


@app.get("/api/day/{date_key}")
def daily(date_key: date, request: Request):
    with store.transaction() as db:
        role = store.user(db, request)["role"]
        s = op.state(op.load(db, date_key.isoformat()))
        for t in s["tickets"]:
            t.pop("code")
        if role not in ("manager", "reception"):
            s.pop("links")
            s.pop("prices")
        if role == "facilities":
            s.pop("tickets")
            s.pop("notices")
        if role != "manager":
            for key in ("readings", "responses", "revenue", "refunds", "refund_due"):
                s.pop(key)
            for t in s.get("tickets", []):
                t.pop("pay", None)
                t.pop("refund", None)
        else:
            s["log"] = [
                dict(r)
                for r in db.execute(
                    """SELECT datetime(ts,'unixepoch','+9 hours') AS time,
                actor,event,detail FROM audit WHERE day=? ORDER BY id DESC LIMIT 80""",
                    (s["date"],),
                )
            ]
        return s


def change(request, key, version, roles, event, body=None):
    with store.transaction() as db:
        actor = store.user(db, request, *roles)
        day = op.load(db, key.isoformat())
        d.require(
            day["version"] == version, "Dữ liệu đã thay đổi. Tải lại trước khi lưu."
        )
        detail = body.model_dump_json() if body else ""
        if event == "withdraw":
            day["settings"]["signal"] = "withdrawn"
            day["review"] = True
        elif event == "close":
            op.close(day)
        elif event == "readings":
            d.require(
                day["date"] <= day["today"], "Không nhập số đo cho ngày tương lai."
            )
            day["readings"] = body.model_dump()
        else:
            handler = {
                "energy": op.energy,
                "capacity": op.capacity,
                "roster": op.roster,
                "desk": op.desk,
            }[event]
            handler(day, body)
            if event == "desk":
                detail = f"{body.action} #{body.number}"
            if event == "roster":
                detail = str(len(day["prices"]))
        op.save(db, day, actor["name"], event, detail)
    return True


@app.post("/api/day/{key}/energy")
def energy(request: Request, key: date, version: int, body: op.Energy):
    return change(request, key, version, ["facilities"], "energy", body)


@app.post("/api/day/{key}/capacity")
def capacity(request: Request, key: date, version: int, body: op.Capacity):
    return change(request, key, version, ["manager"], "capacity", body)


@app.post("/api/day/{key}/roster")
def roster(request: Request, key: date, version: int, body: op.Roster):
    return change(request, key, version, ["manager", "reception"], "roster", body)


@app.post("/api/day/{key}/desk")
def desk(request: Request, key: date, version: int, body: op.Desk):
    roles = {
        "notify": ["reception", "manager"],
        "refund": ["manager"],
        "enter": ["pool"],
        "pay": ["pool"],
    }
    return change(request, key, version, roles[body.action], "desk", body)


@app.post("/api/day/{key}/readings")
def readings(request: Request, key: date, version: int, body: op.Readings):
    return change(request, key, version, ["manager"], "readings", body)


@app.post("/api/day/{key}/{event}")
def control(
    request: Request, key: date, version: int, event: Literal["withdraw", "close"]
):
    return change(
        request,
        key,
        version,
        ["manager"] if event == "close" else ["facilities"],
        event,
    )


class Guest(op.Model):
    day: date
    token: str = Field(min_length=40, max_length=60)
    action: Literal["view", "reserve", "cancel", "survey"] = "view"
    size: int = Field(default=1, ge=1, le=2)
    minutes: int | None = Field(None, ge=0, le=1440)


@app.post("/api/guest")
def guest(body: Guest):
    with store.transaction() as db:
        day = op.load(db, body.day.isoformat())
        room = next((r for r, v in day["links"].items() if v == body.token), None)
        if not room:
            raise HTTPException(404, "Liên kết không hợp lệ.")

        def current():
            return next(
                (t for t in reversed(day["tickets"]) if t["room"] == room), None
            )

        if body.action == "reserve":
            d.require(not op.state(day)["reasons"], "Chưa mở bán.")
            d.reserve(day, room, body.size)
        if body.action == "cancel":
            d.require(current(), "Chưa đặt vé.")
            d.ticket_action(day, current()["code"], "cancel")
        if body.action == "survey":
            d.require(
                day["time"] >= "11:00" and body.minutes is not None,
                "Chỉ khảo sát sau khi trả phòng.",
            )
            day["responses"][room] = body.minutes
        if body.action != "view":
            op.save(db, day, "room-" + room, body.action)
        s = op.state(day)
        price = day["prices"][room]
        t = current()
        ticket = None
        if t:
            ticket = {k: t[k] for k in ("size", "status", "entered")}
            if t["status"] in ("reserved", "paid"):
                buf = io.BytesIO()
                segno.make_qr(t["code"]).save(buf, kind="png", scale=7)
                ticket.update(
                    qr=base64.b64encode(buf.getvalue()).decode(), code=t["code"]
                )
        return {
            "room": room,
            "price": price,
            "ticket": ticket,
            "closed": s["closed"],
            "time": s["time"],
            "surveyed": room in s["responses"],
            "left": s["left"][price],
            "reasons": s["reasons"],
        }


@app.get("/api/export/{key}")
def export(key: date, request: Request):
    with store.transaction() as db:
        store.user(db, request, "manager")
        s = op.state(op.load(db, key.isoformat()))
    output = io.StringIO()
    w = csv.writer(output)
    m = s["readings"] or {k: None for k in op.Readings.model_fields}
    w.writerow(
        [
            "date",
            "admissions",
            "net_collected",
            "refund_due",
            "refunded",
            "plan_kwh",
            "shift_kwh",
            *m,
        ]
    )
    w.writerow(
        [
            key,
            s["admissions"],
            s["revenue"],
            s["refund_due"],
            s["refunds"],
            s["settings"]["approved_kwh"],
            s["shift"],
            *m.values(),
        ]
    )
    w.writerow(
        ["room", "price", "admissions", "minutes", "ticket_status", "party_size"]
    )
    for room, price in sorted(s["prices"].items()):
        t = next((t for t in reversed(s["tickets"]) if t["room"] == room), {})
        w.writerow(
            [
                room,
                price,
                t.get("size") if t.get("entered") else 0,
                s["responses"].get(room),
                t.get("status"),
                t.get("size"),
            ]
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=pass-{key}.csv"},
    )


@app.get("/base.css")
def base():
    return FileResponse(ROOT / "static/style.css")


app.mount("/", StaticFiles(directory=ROOT / "portal", html=True))
