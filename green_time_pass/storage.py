import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

DB = Path(os.getenv("PASS_DB", Path(__file__).with_name("operations.sqlite")))
router = APIRouter()
hasher = PasswordHasher()
Role = Literal["manager", "facilities", "reception", "pool"]


@contextmanager
def transaction():
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        yield db


def init():
    with transaction() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          name TEXT PRIMARY KEY, password TEXT NOT NULL, role TEXT NOT NULL, enabled INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS sessions(
          digest TEXT PRIMARY KEY, name TEXT REFERENCES users, expires INTEGER);
        CREATE TABLE IF NOT EXISTS failures(ip TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS days(date TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY, ts INTEGER DEFAULT (unixepoch()), actor TEXT, day TEXT, event TEXT, detail TEXT);
        CREATE INDEX IF NOT EXISTS daily_log ON audit(day,id);
        """)


def audit(db, actor, day, event, detail=""):
    db.execute(
        "INSERT INTO audit(actor,day,event,detail) VALUES(?,?,?,?)",
        (actor, day, event, detail),
    )


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def user(db, req, *roles):
    row = db.execute(
        """SELECT users.name,role FROM sessions JOIN users USING(name)
        WHERE enabled AND digest=? AND expires>unixepoch()""",
        (digest(req.cookies.get("pass_sid", "")),),
    ).fetchone()
    if not row:
        raise HTTPException(401, "Vui lòng đăng nhập.")
    if roles and row["role"] not in roles:
        raise HTTPException(403, "Tài khoản không có quyền thực hiện thao tác này.")
    return dict(row)


class Credentials(BaseModel):
    name: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,40}$")
    password: SecretStr = Field(min_length=12, max_length=128)


class Account(Credentials):
    role: Role


@router.get("/session")
def session(request: Request):
    with transaction() as db:
        if not db.execute("SELECT 1 FROM users").fetchone():
            return {"setup": True}
        return user(db, request)


def create(db, account, role, actor):
    if db.execute("SELECT 1 FROM users WHERE name=?", (account.name,)).fetchone():
        raise HTTPException(409, "Tên đăng nhập đã tồn tại.")
    db.execute(
        "INSERT INTO users(name,password,role) VALUES(?,?,?)",
        (account.name, hasher.hash(account.password.get_secret_value()), role),
    )
    audit(db, actor, None, "create", account.name + " / " + role)


@router.post("/setup")
def setup(body: Credentials, request: Request):
    if request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "Khởi tạo trên máy chủ.")
    with transaction() as db:
        if db.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(409, "Hệ thống đã có quản lý.")
        create(db, body, "manager", body.name)
    return True


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    ip = request.client.host
    with transaction() as db:
        db.execute("DELETE FROM failures WHERE ts<unixepoch()-300")
        if (
            db.execute("SELECT count(*) FROM failures WHERE ip=?", (ip,)).fetchone()[0]
            >= 8
        ):
            raise HTTPException(429, "Quá nhiều lần thử. Hãy chờ 5 phút.")
        row = db.execute(
            "SELECT * FROM users WHERE enabled AND name=?", (body.name,)
        ).fetchone()
        try:
            if row and hasher.verify(row["password"], body.password.get_secret_value()):
                raw = secrets.token_urlsafe(32)
                db.execute(
                    "DELETE FROM sessions WHERE expires<=unixepoch() OR digest=?",
                    (digest(request.cookies.get("pass_sid", "")),),
                )
                db.execute(
                    "INSERT INTO sessions VALUES(?,?,?)",
                    (digest(raw), body.name, int(time.time()) + 28800),
                )
                response.set_cookie(
                    "pass_sid",
                    raw,
                    httponly=True,
                    samesite="strict",
                    secure=request.url.scheme == "https",
                    max_age=28800,
                )
                audit(db, body.name, None, "login")
                return {"name": body.name, "role": row["role"]}
        except VerifyMismatchError:
            pass
        db.execute("INSERT INTO failures VALUES(?,unixepoch())", (ip,))
    raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu.")


@router.post("/logout")
def logout(request: Request, response: Response):
    with transaction() as db:
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (digest(request.cookies.get("pass_sid", "")),),
        )
    response.delete_cookie("pass_sid")
    return True


@router.get("/users")
def accounts(request: Request):
    with transaction() as db:
        user(db, request, "manager")
        return [
            dict(r)
            for r in db.execute("SELECT name,role,enabled FROM users ORDER BY name")
        ]


@router.post("/users")
def add(body: Account, request: Request):
    with transaction() as db:
        actor = user(db, request, "manager")
        create(db, body, body.role, actor["name"])
    return True


@router.post("/users/{name}/disable")
def disable(name: str, request: Request):
    with transaction() as db:
        actor = user(db, request, "manager")
        if name == actor["name"]:
            raise HTTPException(409, "Không thể tự khóa tài khoản.")
        db.execute("UPDATE users SET enabled=0 WHERE name=?", (name,))
        db.execute("DELETE FROM sessions WHERE name=?", (name,))
        audit(db, actor["name"], None, "disable", name)
    return True
