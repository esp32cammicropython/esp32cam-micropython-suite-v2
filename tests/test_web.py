"""End-to-end tests: the real web server on localhost with a fake camera."""
import asyncio
import json
import os
import tempfile
import unittest

from tests import make_config
from esp32cam import pages, sd as sd_module
from esp32cam.alerts import Alerts
from esp32cam.camera_broker import CameraBroker
from esp32cam.sentry import Sentry
from esp32cam.httpd import WebServer
from esp32cam.recorder import VideoRecorder, iter_frames
from esp32cam.sd import SDManager

JPEG = b"\xff\xd8fake\xff\xd9"
PASSWORD = "a long test password"


class FakeCamera:
    async def capture(self):
        return JPEG


class FakeWifi:
    def scan(self):
        return ["HomeNet"]


class ServerCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.dir.name)
        self.cfg.set("sd.mount_point", self.dir.name)
        self.cfg.set("sd.gallery_dir", self.dir.name + "/captures")
        os.mkdir(self.dir.name + "/captures")
        sd_module._is_mounted = True
        sd = SDManager(cfg=self.cfg)
        broker = CameraBroker(FakeCamera())
        self.reboots = []
        self.alerts = Alerts(self.cfg, sd)
        self.sentry = Sentry(self.cfg, broker, self.alerts)
        self.web = WebServer(self.cfg, broker=broker, sd=sd, wifi=FakeWifi(), sentry=self.sentry,
                             recorder=VideoRecorder(broker, sd),
                             reboot=lambda: self.reboots.append(1))
        self.server = await asyncio.start_server(self.web.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.cookies = {}

    async def asyncTearDown(self):
        self.server.close()
        sd_module._is_mounted = False
        self.dir.cleanup()

    async def request(self, method, path, data=None, headers=None, csrf=True):
        head = {"Host": "127.0.0.1"}
        body = b""
        if data is not None:
            body = json.dumps(data).encode()
            head["Content-Type"] = "application/json"
            head["Content-Length"] = str(len(body))
        if self.cookies:
            head["Cookie"] = "; ".join("%s=%s" % c for c in self.cookies.items())
            if csrf:
                head["X-CSRF-Token"] = self.cookies.get("esp32cam_csrf", "")
        head.update(headers or {})
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        lines = "".join("%s: %s\r\n" % h for h in head.items())
        writer.write(("%s %s HTTP/1.1\r\n%s\r\n" % (method, path, lines)).encode())
        # A browser may send the body separately from the headers.
        await writer.drain()
        await asyncio.sleep(0.01)
        writer.write(body)
        reply = await asyncio.wait_for(reader.read(), 10)
        writer.close()
        top, _, content = reply.partition(b"\r\n\r\n")
        for line in top.decode().split("\r\n"):
            if line.startswith("Set-Cookie: "):
                key, value = line[12:].split(";")[0].split("=", 1)
                self.cookies[key] = value
        return int(top.split()[1]), top, content

    async def set_up(self, **extra):
        data = {"password": PASSWORD, "ssid": "", "mode": "web"}
        data.update(extra)
        return await self.request("POST", "/api/setup", data)


class TestFirstRunAndSignIn(ServerCase):
    async def test_new_camera_shows_setup_and_locks_everything_else(self):
        status, _, body = await self.request("GET", "/")
        self.assertIn(b"Set up your camera", body)
        for path in ("/api/config", "/mjpeg", "/capture", "/gallery", "/settings"):
            self.assertEqual((await self.request("GET", path))[0], 401, path)
        self.assertEqual((await self.request("POST", "/api/reboot", {}))[0], 403)

    async def test_setup_saves_wifi_with_non_ascii_password(self):
        status, _, _ = await self.set_up(ssid="Café", wifi_password="señal 123")
        self.assertEqual(status, 200)
        with open(self.cfg._filepath) as handle:
            saved = json.load(handle)
        self.assertEqual(saved["wifi"]["sta"], dict(saved["wifi"]["sta"],
                         ssid="Café", password="señal 123"))
        await asyncio.sleep(1.7)
        self.assertEqual(self.reboots, [1])

    async def test_setup_only_once(self):
        await self.set_up()
        self.cookies = {}
        self.assertEqual((await self.set_up())[0], 403)

    async def test_damaged_config_cannot_be_claimed(self):
        self.cfg.corrupt = True
        self.assertEqual((await self.set_up())[0], 403)

    async def test_login_and_logout(self):
        await self.set_up()
        self.cookies = {}
        wrong = await self.request("POST", "/api/auth/login", {"password": "nope"})
        self.assertEqual(wrong[0], 401)
        ok = await self.request("POST", "/api/auth/login", {"password": PASSWORD})
        self.assertEqual(ok[0], 200)
        self.assertEqual((await self.request("GET", "/api/config"))[0], 200)
        await self.request("POST", "/api/auth/logout", {})
        self.assertEqual((await self.request("GET", "/api/config"))[0], 401)

    async def test_writes_need_csrf_token(self):
        await self.set_up()
        self.assertEqual((await self.request("POST", "/api/snap", {}, csrf=False))[0], 403)


class TestSignedIn(ServerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.set_up()

    async def test_config_never_contains_secrets(self):
        self.cfg.set("wifi.sta.password", "wifi-secret")
        self.cfg.set("mqtt.password", "mqtt-secret")
        _, _, body = await self.request("GET", "/api/config")
        self.assertNotIn(b"secret", body)
        self.assertNotIn(b"password_hash", body)
        self.assertNotIn(b"password_salt", body)

    async def test_settings_are_validated_and_merged(self):
        self.cfg.set("wifi.sta.hostname", "porch")
        self.cfg.set("mqtt.password", "keep")
        ok = await self.request("POST", "/api/settings", {"changes": {
            "camera.quality": 60, "mqtt.password": ""}})
        self.assertEqual(ok[0], 200)
        self.assertEqual(self.cfg.get("camera.quality"), 60)
        self.assertEqual(self.cfg.get("mqtt.password"), "keep")
        self.assertEqual(self.cfg.get("wifi.sta.hostname"), "porch")
        for bad in ({"camera.quality": 101}, {"auth.password_hash": ""},
                    {"nonsense": 1}, {"camera": {}}):
            reply = await self.request("POST", "/api/settings", {"changes": bad})
            self.assertEqual(reply[0], 400, bad)
        self.assertEqual(self.cfg.get("camera.quality"), 60)

    async def test_change_password(self):
        reply = await self.request("POST", "/api/password",
                                   {"current": PASSWORD, "new": "another long one"})
        self.assertEqual(reply[0], 200)
        self.cookies = {}
        self.assertEqual((await self.request(
            "POST", "/api/auth/login", {"password": "another long one"}))[0], 200)

    async def test_photo_gallery_and_delete(self):
        _, _, body = await self.request("POST", "/api/snap", {})
        name = json.loads(body)["file"]
        self.assertIn(name.encode(), (await self.request("GET", "/gallery"))[2])
        self.assertEqual((await self.request("GET", "/gallery/" + name))[2], JPEG)
        await self.request("POST", "/api/delete", {"name": name})
        self.assertEqual((await self.request("GET", "/gallery/" + name))[0], 404)

    async def test_paths_cannot_escape_gallery(self):
        for path in ("/gallery/..%2Fconfig.json", "/gallery/config.json",
                     "/gallery/%2e%2e%2fx.jpg"):
            self.assertEqual((await self.request("GET", path))[0], 400, path)
        reply = await self.request("POST", "/api/delete", {"name": "../x.jpg"})
        self.assertEqual(reply[0], 400)

    async def test_record_and_play_back(self):
        _, _, body = await self.request("POST", "/api/video/start", {"fps": 10})
        name = json.loads(body)["file"]
        await asyncio.sleep(0.35)
        await self.request("POST", "/api/video/stop", {})
        _, top, body = await self.request("GET", "/play/" + name)
        self.assertIn(b"multipart/x-mixed-replace", top)
        self.assertGreaterEqual(body.count(JPEG), 2)

    async def test_viewer_limit(self):
        self.web.streams = self.web.max_streams
        self.assertEqual((await self.request("GET", "/mjpeg"))[0], 503)

    async def test_silent_client_is_dropped(self):
        self.web.timeout = 0.1
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
        writer.close()


class TestNewPages(ServerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.set_up(mode="motion")

    async def test_motion_setup_and_page(self):
        self.assertTrue(self.cfg.get("motion.enabled"))
        self.assertEqual(self.cfg.get("app.mode"), "web")
        self.assertIn(b"Tap squares", (await self.request("GET", "/motion"))[2])
        self.assertIn(b"score", (await self.request("GET", "/api/motion/score"))[2])
        ok = await self.request("POST", "/api/settings",
                                {"changes": {"motion.ignore": "1" * 48}})
        self.assertEqual(ok[0], 200)

    async def test_ring_button_and_repeat_limit(self):
        self.assertEqual((await self.request("POST", "/api/ring", {}))[0], 200)
        self.assertEqual((await self.request("POST", "/api/ring", {}))[0], 409)
        self.assertEqual(self.alerts.history[0]["event"], "ring")
        self.assertEqual(len(self.alerts.history[0]["files"]), 3)

    async def test_player_has_save_frame(self):
        body = (await self.request("GET", "/view/video_20260101-000000_3fps.mjpeg"))[2]
        self.assertIn(b"Save this frame", body)


class TestCaptivePortal(ServerCase):
    async def test_other_hosts_are_redirected_in_ap_mode(self):
        self.web.ap_ip = "192.168.4.1"
        status, top, _ = await self.request(
            "GET", "/generate_204", headers={"Host": "connectivitycheck.gstatic.com"})
        self.assertEqual(status, 302)
        self.assertIn(b"Location: http://192.168.4.1/", top)


class TestHelpers(unittest.TestCase):
    def test_frames_split_across_chunks(self):
        import io
        data = io.BytesIO(JPEG * 3)
        self.assertEqual(list(iter_frames(data, chunk_size=3)), [JPEG] * 3)

    def test_gallery_escapes_names_and_sorts_by_time(self):
        self.assertNotIn("<x>", pages.gallery(["<x>.jpg"], 0, False))
        names = ["video_20260101-000000_5fps.mjpeg", "motion_20261231-000000.jpg"]
        self.assertEqual(sorted(names, key=sd_module.capture_time, reverse=True)[0],
                         "motion_20261231-000000.jpg")


if __name__ == "__main__":
    unittest.main()
