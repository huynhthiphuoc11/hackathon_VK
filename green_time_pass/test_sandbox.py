import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from . import sandbox


class SandboxTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db = patch.object(sandbox, "DB", Path(directory.name) / "sim.sqlite")
        db.start()
        self.addCleanup(db.stop)
        self.client = TestClient(sandbox.app, headers={"X-Sandbox": "1"})
        self.addCleanup(self.client.close)
        self.s = self.client.get("/api/state").json()
        self.room = next(r for r, p in self.s["prices"].items() if p == 28000)

    def act(self, event, status=200, **kw):
        result = self.client.post(
            "/api/action",
            json={
                "event": event,
                "version": self.s["revision"],
                "room": self.room,
                **kw,
            },
        )
        self.assertEqual(result.status_code, status, result.text[:100])
        if status == 200:
            self.s = result.json()

    def test_scenario_and_missing(self):
        self.assertEqual(len(self.s["messages"]), 50)
        self.assertNotIn("151", self.s["prices"])
        self.act("example")
        self.assertEqual(
            (self.s["admissions"], self.s["profit"], self.s["shift"]), (17, 40000, 46)
        )
        self.assertIn("40000", self.client.get("/api/report.csv").text)
        self.act("missing")
        self.assertIsNone(self.s["shift"])
        self.act("report")
        self.assertEqual(self.s["shift"], 46)
        self.act("reset")
        self.assertEqual(self.s["payments"], [])

    def test_pay_and_refund(self):
        self.act("reserve", size=2)
        code = self.s["tickets"][0]["code"]
        self.act("withdraw")
        self.act("noon")
        self.act("decline")
        self.assertEqual(self.s["revenue"], 0)
        self.act("pay")
        self.act("pay", 409)
        self.assertEqual(self.s["revenue"], 56000)
        self.act("enter", 409, code="bad")
        self.act("enter", code=code)
        self.act("enter", 409, code=code)
        self.act("close")
        self.assertEqual(self.s["refunds"], 56000)
        self.assertEqual(sum(p["amount"] for p in self.s["payments"]), 0)
        self.assertEqual(self.s["notices"], [])
        self.act("close", 409)

    def test_cancel_and_expire(self):
        self.act("withdraw")
        self.act("reserve", 409)
        self.act("restore")
        self.act("reserve")
        self.act("cancel")
        self.assertEqual(self.s["left"]["28000"], 12)
        self.act("reserve")
        self.act("expire")
        self.act("pay", 409)
        self.assertEqual(self.s["tickets"][-1]["status"], "expired")
