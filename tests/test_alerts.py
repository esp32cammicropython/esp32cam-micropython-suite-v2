"""Delivery to real local HTTP servers, including an outage."""
import asyncio
import base64
import json
import os
import tempfile
import unittest
from unittest import mock

from tests import make_config
from esp32cam import push, sd as sd_module
from esp32cam.alerts import Alerts, in_hours
from esp32cam.sd import SDManager

PHOTO = b"\xff\xd8" + os.urandom(9000) + b"\xff\xd9"


class Sink:
    def __init__(self):
        self.requests = []
        self.status = b"200 OK"

    async def handle(self, reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        length = int(head.split("Content-Length: ")[1].split("\r\n")[0])
        self.requests.append((head, await reader.readexactly(length)))
        writer.write(b"HTTP/1.1 " + self.status + b"\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()


class Case(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.dir.name)
        self.cfg.set("sd.mount_point", self.dir.name)
        self.cfg.set("sd.gallery_dir", self.dir.name + "/captures")
        os.mkdir(self.dir.name + "/captures")
        sd_module._is_mounted = True
        self.sink = Sink()
        self.server = await asyncio.start_server(self.sink.handle, "127.0.0.1", 0)
        self.url = "http://127.0.0.1:%d" % self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        sd_module._is_mounted = False
        self.dir.cleanup()

    def enable(self, *names):
        self.cfg.set("webhook.enabled", "webhook" in names)
        self.cfg.set("webhook.url", self.url + "/hook")
        self.cfg.set("ntfy.enabled", "ntfy" in names)
        self.cfg.set("ntfy.url", self.url)
        self.cfg.set("ntfy.topic", "my-door")


class TestFormats(Case):
    async def test_webhook_json_with_photo(self):
        self.enable("webhook")
        self.assertTrue(await push.webhook(self.cfg, {"event": "ring"}, PHOTO))
        body = json.loads(self.sink.requests[0][1])
        self.assertEqual(base64.b64decode(body["image_base64"]), PHOTO)

    async def test_ntfy_attaches_the_photo_and_links_to_the_camera(self):
        self.enable("ntfy")
        self.assertTrue(await push.ntfy(self.cfg, "Door", "Ring", PHOTO, "http://cam/"))
        head, body = self.sink.requests[0]
        self.assertTrue(head.startswith("PUT /my-door HTTP/1.1"))
        self.assertIn("Click: http://cam/", head)
        self.assertEqual(body, PHOTO)

    async def test_telegram_multipart(self):
        self.cfg.set("telegram.token", "1:abc")
        self.cfg.set("telegram.chat_id", "42")
        sent = []

        async def fake(method, url, headers, parts):
            sent.append((url, parts))
            return True, None

        with mock.patch.object(push, "_exchange", fake):
            self.assertTrue(await push.telegram(self.cfg, "hello", PHOTO))
        url, parts = sent[0]
        self.assertEqual(url[3], "/bot1:abc/sendPhoto")
        self.assertIn(b'name="chat_id"\r\n\r\n42', parts[0])
        self.assertEqual(parts[1], PHOTO)


class TestOutbox(Case):
    async def test_alert_waits_out_an_outage_and_survives_restart(self):
        self.enable("ntfy", "webhook")
        self.sink.status = b"503 Down"
        alerts = Alerts(self.cfg, SDManager(cfg=self.cfg))
        alerts.emit("ring", [PHOTO, PHOTO, PHOTO])
        self.assertFalse(await alerts.flush())
        self.assertEqual(alerts.queued(), 1)

        self.sink.status = b"200 OK"
        self.sink.requests = []
        after_restart = Alerts(self.cfg, SDManager(cfg=self.cfg))
        self.assertTrue(await after_restart.flush())
        self.assertEqual(after_restart.queued(), 0)
        self.assertEqual(len(self.sink.requests), 2)

    async def test_only_failed_channels_are_retried(self):
        self.enable("ntfy", "webhook")
        alerts = Alerts(self.cfg, SDManager(cfg=self.cfg))
        calls = []

        async def send(channel, job, photo):
            calls.append(channel)
            return channel == "ntfy" or len(calls) > 2

        with mock.patch.object(alerts, "_send", send):
            alerts.emit("motion", [PHOTO])
            self.assertFalse(await alerts.flush())
            self.assertTrue(await alerts.flush())
        self.assertEqual(calls, ["ntfy", "webhook", "webhook"])

    async def test_works_without_a_card(self):
        self.enable("webhook")
        alerts = Alerts(self.cfg, None)
        for _ in range(5):
            alerts.emit("ring", [PHOTO])
        self.assertEqual(alerts.queued(), 3)
        self.assertTrue(await alerts.flush())


class TestMqtt(Case):
    async def test_ring_publishes_event_for_the_chime_and_clears_queue(self):
        self.cfg.set("mqtt.enabled", True)
        client = mock.MagicMock(connected=True, prefix="cam")
        alerts = Alerts(self.cfg, SDManager(cfg=self.cfg))
        with mock.patch.object(alerts, "mqtt", return_value=client):
            alerts.emit("ring", [PHOTO])
            self.assertTrue(await alerts.flush())
        client.publish.assert_any_call("cam/doorbell", b'{"event_type": "ring"}')
        client.publish_image.assert_called_once_with("image", PHOTO)
        self.assertEqual(alerts.queued(), 0)


class TestDiscovery(unittest.TestCase):
    def test_doorbell_entities(self):
        from esp32cam.ha_discovery import HADiscovery
        cfg = make_config(tempfile.mkdtemp())
        cfg.set("app.mode", "doorbell")
        client = mock.MagicMock(prefix="cam")
        HADiscovery(client, cfg).publish_all()
        topics = [c[0][0] for c in client.publish.call_args_list]
        self.assertTrue(any("/event/" in t for t in topics), topics)


class TestHours(unittest.TestCase):
    def test_ranges_may_cross_midnight(self):
        self.assertTrue(in_hours("22-7", 23))
        self.assertTrue(in_hours("22-7", 3))
        self.assertFalse(in_hours("22-7", 12))
        self.assertTrue(in_hours("9-17", 9))
        self.assertFalse(in_hours("", 9))


if __name__ == "__main__":
    unittest.main()
