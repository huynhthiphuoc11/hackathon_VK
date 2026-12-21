import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from . import live, operations, storage


class OperationsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for p in (
            patch.object(storage, "DB", Path(temp.name) / "test.sqlite"),
            patch.object(
                operations,
                "now",
                lambda: datetime(
                    2027, 1, 8, self.hour, self.minute, tzinfo=operations.KST
                ),
            ),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.hour, self.minute = 9, 0
        self.path = "/api/day/2027-01-08"
        self.staff = {}
        for role in ("manager", "facilities", "pool", "reception", "guest"):
            client = TestClient(
                live.app, base_url="http://localhost", headers={"X-Pass": "1"}
            )
            self.addCleanup(client.close)
            self.staff[role] = client
            if role == "guest":
                continue
            creds = {"name": role, "password": secrets.token_urlsafe(24)}
            if role == "manager":
                storage.init()
                self.manager = client
                self.post(client, "/api/setup", creds)
            else:
                self.post(self.manager, "/api/users", {**creds, "role": role})
            self.post(client, "/api/login", creds)
        self.update(
            "facilities",
            "energy",
            dict(
                source="test",
                start=12,
                end=14,
                expires="2027-01-08T10:00",
                spare_kw=30,
                tank_kwh=80,
                demand_kwh=70,
                approved_kwh=60,
            ),
        )
        self.update(
            "manager",
            "capacity",
            dict(pool=40, existing=1, held=1, lockers=2, bags=20, manager=True),
        )
        self.update(
            "reception",
            "roster",
            dict(rooms=[{"room": str(i), "included": i == 5} for i in range(1, 6)]),
        )
        self.token = next(iter(self.state()["links"].values()))

    def post(self, c, path, body, status=200):
        res = c.post(path, json=body)
        self.assertEqual(res.status_code, status, res.text[:250])
        return res.json()

    def state(self):
        return self.manager.get(self.path).json()

    def update(self, role, action, data, status=200):
        return self.post(
            self.staff[role],
            self.path + "/" + action + "?version=" + str(self.state()["version"]),
            data,
            status,
        )

    def guest(self, action, status=200, **kw):
        return self.post(
            self.staff["guest"],
            "/api/guest",
            dict(day="2027-01-08", token=self.token, action=action, **kw),
            status,
        )

    def test_permissions(self):
        self.assertEqual(self.staff["guest"].get(self.path).status_code, 401)
        self.assertNotIn("links", self.staff["pool"].get(self.path).json())
        self.update("manager", "withdraw", {}, 403)
        self.post(self.manager, "/api/users/pool/disable", {})
        self.assertEqual(self.staff["pool"].get(self.path).status_code, 401)
        self.assertNotIn("5", self.state()["links"])
        self.assertNotIn("links", self.guest("view"))
        self.post(self.manager, self.path + "/close?version=0", {}, 409)

    def test_transaction(self):
        code = self.guest("reserve")["ticket"]["code"]
        self.update("facilities", "withdraw", {})
        self.assertNotIn("code", self.state()["tickets"][0])
        self.hour = 12
        self.update("pool", "desk", dict(action="pay", number=1, reference="p-1"))
        self.update("pool", "desk", dict(action="enter", number=1, code="bad"), 409)
        self.update("pool", "desk", dict(action="enter", number=1, code=code))
        self.update("pool", "desk", dict(action="enter", number=1, code=code), 409)
        self.update("manager", "close", {})
        self.assertGreater(self.state()["refund_due"], 0)
        self.update("manager", "desk", dict(action="refund", number=1, reference="R-1"))
        self.assertEqual(self.state()["revenue"], 0)
        self.assertEqual(self.guest("view")["ticket"]["status"], "refunded")
        self.guest("survey", minutes=15)
        self.assertEqual(len(self.state()["responses"]), 1)

    def test_race(self):
        s = self.state()

        def book(room):
            return (
                self.staff["guest"]
                .post(
                    "/api/guest",
                    json=dict(day=s["date"], token=s["links"][room], action="reserve"),
                )
                .status_code
            )

        with ThreadPoolExecutor(2) as ex:
            self.assertEqual(
                sorted(ex.map(book, [r for r, p in s["prices"].items() if p == 28000])),
                [200, 409],
            )

    def test_expiry(self):
        self.guest("reserve")
        self.guest("cancel")
        self.hour = 10
        self.guest("reserve", 409)
        self.assertEqual(self.state()["settings"]["signal"], "expired")
        self.assertEqual(self.manager.get("/api/day/2027-01-09").json()["tickets"], [])
        self.update(
            "manager",
            "readings",
            dict(
                extra=200,
                variable=50,
                midday=90,
                evening=20,
                base_midday=40,
                base_evening=60,
            ),
        )
        self.assertEqual(self.state()["shift"], 40)
        self.assertIn("40.0", self.manager.get("/api/export/2027-01-08").text)
