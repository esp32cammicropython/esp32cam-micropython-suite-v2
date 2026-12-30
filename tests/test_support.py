"""Diagnostics report, backup and restore, and review regressions."""
import asyncio
import json
import os
import tempfile
import unittest
from unittest import mock

from tests import make_config, ROOT
from tests.test_web import ServerCase, PASSWORD
from tests.test_alerts import Case, PHOTO
from esp32cam import log, report, sd as sd_module
from esp32cam.alerts import Alerts
from esp32cam.sd import SDManager


class TestBrokenChannel(Case):
    async def test_one_failing_channel_does_not_block_later_alerts(self):
        self.enable("ntfy", "webhook")
        alerts = Alerts(self.cfg, SDManager(cfg=self.cfg))
        sent = []

        async def send(channel, job, photo):
            sent.append((channel, job["data"]["event"]))
            return channel == "ntfy"

        with mock.patch.object(alerts, "_send", send):
            alerts.emit("ring", [PHOTO])
            alerts.emit("motion", [PHOTO])
            self.assertFalse(await alerts.flush())
        self.assertIn(("ntfy", "motion"), sent)
        self.assertEqual([s for s in sent if s[0] == "webhook"], [("webhook", "ring")])
        self.assertEqual(alerts.queued(), 2)
        self.assertIn("FAILED", alerts.last_result["webhook"])

    async def test_old_ring_does_not_chime_late(self):
        client = mock.MagicMock(prefix="cam", connected=True)
        alerts = Alerts(self.cfg, None)
        with mock.patch.object(alerts, "mqtt", return_value=client):
            alerts._publish({"clock": True,
                             "data": {"event": "ring", "timestamp": 1000}}, None)
        client.publish.assert_not_called()


class TestReport(unittest.TestCase):
    def test_private_values_are_hidden(self):
        cfg = make_config(tempfile.mkdtemp())
        cfg.set("wifi.sta.ssid", "SmithFamily")
        cfg.set("wifi.sta.password", "hunter2hunter2")
        cfg.set("ntfy.topic", "secret-door-topic")
        cfg.set("webhook.url", "https://hooks.example.org/abc123")
        log.get_logger("t").warning("SmithFamily hunter2hunter2 secret-door-topic")
        log.get_logger("t").warning("Could not reach hooks.example.org")
        text = report.build(cfg, {}, [("Camera", "ok")],
                            crash_path="/nonexistent")
        for private in ("SmithFamily", "hunter2", "secret-door", "example.org"):
            self.assertNotIn(private, text)
        self.assertIn("Recent log", text)


class TestBackup(ServerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.set_up()
        self.cfg.set("mqtt.password", "broker-secret")

    async def post(self, path, data):
        status, _, body = await self.request("POST", path, data)
        return status, json.loads(body)

    async def test_secrets_need_the_password(self):
        _, data = await self.post("/api/backup", {})
        self.assertEqual(data["settings"]["mqtt"]["password"], "")
        self.assertNotIn("auth", data["settings"])
        self.assertEqual((await self.post("/api/backup", {"secrets": True}))[0], 401)
        _, data = await self.post("/api/backup",
                                  {"secrets": True, "password": PASSWORD})
        self.assertEqual(data["settings"]["mqtt"]["password"], "broker-secret")

    async def test_restore_keeps_password_and_skips_bad_values(self):
        _, backup = await self.post("/api/backup", {})
        settings = backup["settings"]
        settings["camera"]["quality"] = 40
        settings["led"]["gpio"] = 999
        settings["auth"] = {"password_hash": ""}
        status, reply = await self.post("/api/restore", {"settings": settings})
        self.assertEqual(status, 200, reply)
        self.assertEqual(reply["skipped"], ["led.gpio"])
        self.assertEqual(self.cfg.get("camera.quality"), 40)
        self.assertEqual(self.cfg.get("mqtt.password"), "broker-secret")
        self.assertTrue(self.web.auth.is_configured())

    async def test_report_and_page(self):
        self.assertIn(b"Copy report", (await self.request("GET", "/diagnostics"))[2])
        self.assertIn(b"ESP32-CAM Suite", (await self.request("GET", "/api/report"))[2])
        self.cookies = {}
        self.assertEqual((await self.request("GET", "/api/report"))[0], 401)


if __name__ == "__main__":
    unittest.main()
