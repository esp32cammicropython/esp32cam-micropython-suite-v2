"""
The one web server: live view, photos, recording, gallery and settings.

Everything except the sign-in / first-run pages needs an administrator
session, in every mode including crash recovery. Plain HTTP: keep it on a
network you trust (SECURITY.md).

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
import gc
import json
import os

from . import pages, report, update
from .auth import AuthManager
from .compat import ticks_ms, ticks_diff
from .config import DEFAULTS, HEADLESS_MODES
from .log import get_logger
from .recorder import iter_frames
from .sd import is_capture

log = get_logger("httpd")

_STATUS = {200: "OK", 302: "Found", 400: "Bad Request", 401: "Unauthorized",
           403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
           409: "Conflict", 411: "Length Required", 413: "Payload Too Large",
           431: "Request Header Fields Too Large", 500: "Internal Server Error",
           503: "Service Unavailable"}

# Blank means "leave as it is" (the browser is never sent the stored value).
_SECRETS = ("wifi.sta.password", "wifi.ap.password", "mqtt.password",
            "ntfy.token", "telegram.token")
_MAX_UPDATE_FILE = 65536


class HTTPError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def url_decode(text):
    raw = text.encode("utf-8")
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == 37 and i + 2 < len(raw):  # %
            try:
                out.append(int(raw[i + 1:i + 3].decode(), 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(raw[i])
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeError:
        raise HTTPError(400, "Bad address")


def _reset_board():
    import machine
    machine.reset()


class WebServer:
    max_clients = 5
    max_streams = 2
    max_line = 512
    max_header_bytes = 4096
    max_body = 8192  # room for a settings backup
    timeout = 10

    def __init__(self, config, broker=None, sd=None, recorder=None, led=None,
                 wifi=None, status=None, sentry=None, ap_ip=None,
                 notice="", reboot=_reset_board):
        self.config = config
        self.auth = AuthManager(config)
        self.broker = broker
        self.sd = sd
        self.recorder = recorder
        self.led = led
        self.wifi = wifi
        self.status = status
        self.sentry = sentry
        self._update_until = 0
        self.ap_ip = ap_ip
        self.notice = notice
        self.reboot = reboot
        self.last_activity = ticks_ms()
        self.streams = 0
        self._clients = 0
        self._password_lock = asyncio.Lock()
        self._server = None

    async def start(self, port=80):
        self._server = await asyncio.start_server(self.handle, "0.0.0.0", port)
        log.info("Web server listening on port %d", port)

    def stop(self):
        if self._server:
            self._server.close()
            self._server = None

    # ---------------------------------------------------------------- request
    async def handle(self, reader, writer):
        self._clients += 1
        try:
            if self._clients > self.max_clients:
                raise HTTPError(503, "Server busy")
            method, path, headers, body = await asyncio.wait_for(
                self._read(reader), self.timeout)
            await self._route(writer, method, path, headers, body)
        except HTTPError as e:
            await self._send_json(writer, {"status": "error", "message": e.message},
                                  e.status)
        except asyncio.TimeoutError:
            log.debug("Client too slow; dropped")
        except OSError as e:
            log.debug("Client went away: %s", e)
        except Exception as e:
            log.error("Request failed: %r", e)
            await self._send_json(writer, {"status": "error",
                                           "message": "Internal error"}, 500)
        finally:
            self._clients -= 1
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            gc.collect()

    async def _read(self, reader):
        line = await reader.readline()
        if len(line) > self.max_line or not line.endswith(b"\n"):
            raise HTTPError(400, "Bad request line")
        parts = line.decode("utf-8").split()
        if len(parts) != 3 or not parts[2].startswith("HTTP/"):
            raise HTTPError(400, "Bad request line")
        method, path = parts[0], parts[1]
        headers = {}
        total = 0
        while True:
            line = await reader.readline()
            total += len(line)
            # Browsers send long cookie and user-agent lines.
            if total > self.max_header_bytes or len(headers) > 40:
                raise HTTPError(431, "Headers too large")
            if not line:
                raise HTTPError(400, "Incomplete request")
            if line in (b"\r\n", b"\n"):
                break
            try:
                key, value = line.decode("utf-8").split(":", 1)
            except (ValueError, UnicodeError):
                raise HTTPError(400, "Bad header")
            key = key.strip().lower()
            if key == "content-length" and key in headers:
                raise HTTPError(400, "Duplicate Content-Length")
            headers[key] = value.strip()
        body = b""
        if method == "POST":
            try:
                length = int(headers["content-length"])
            except KeyError:
                raise HTTPError(411, "Content-Length required")
            except ValueError:
                raise HTTPError(400, "Bad Content-Length")
            limit = self.max_body
            # Large bodies only for update files, and only when signed in.
            if path.startswith("/api/update/file?") and self._authorized(headers, True):
                limit = _MAX_UPDATE_FILE
            if not 0 <= length <= limit:
                raise HTTPError(413, "Request too large")
            if length:
                body = await reader.readexactly(length)
        return method, path, headers, body

    def _authorized(self, headers, write=False):
        token = AuthManager.cookie_value(headers.get("cookie", ""), "esp32cam_session")
        return self.auth.is_configured() and self.auth.validate_session(
            token, headers.get("x-csrf-token", ""), write)

    async def _route(self, writer, method, path, headers, body):
        if method == "GET":
            path, _, query = path.partition("?")
            await self._get(writer, path, query, headers)
        elif method == "POST":
            await self._post(writer, path, headers, body)
        else:
            raise HTTPError(405, "Method not allowed")

    async def _get(self, writer, path, query, headers):
        # Captive portal: a phone asking for some other site gets sent here.
        host = headers.get("host", "").split(":")[0]
        own = self.config.get("wifi.sta.hostname", "esp32cam").lower()
        if (self.ap_ip and host and not host.endswith(".local")
                and not host.lower().startswith(own)
                and not host.replace(".", "").isdigit()):
            await self._send(writer, 302, "text/plain", b"",
                             ["Location: http://%s/" % self.ap_ip])
            return
        signed_in = self._authorized(headers)
        if path == "/api/auth/status":
            await self._send_json(writer, {
                "configured": self.auth.is_configured(),
                "damaged": self.config.corrupt})
        elif not signed_in:
            if path == "/api/scan" and not self.auth.is_configured():
                await self._send_json(writer, {"networks": self._scan()})
            elif path in ("/", "/login"):
                if self.auth.is_configured() or self.config.corrupt:
                    await self._send_page(writer, pages.login(self.config.corrupt))
                else:
                    await self._send_page(writer, pages.setup())
            else:
                raise HTTPError(401, "Sign in first")
        else:
            self.last_activity = ticks_ms()
            await self._get_private(writer, path, query)

    async def _get_private(self, writer, path, query):
        if path in ("/", "/login"):
            await self._send_page(writer, pages.home(self.notice))
        elif path == "/motion":
            await self._send_page(writer, pages.motion())
        elif path.startswith("/view/"):
            name = self._safe_name(url_decode(path[6:]))
            await self._send_page(writer, pages.view(name))
        elif path == "/api/motion/score":
            if not self.sentry:
                raise HTTPError(503, "Not available")
            self.sentry.watch()
            await self._send_json(writer, {"score": round(self.sentry.score, 1),
                                           "precise": self.sentry.detector.precise})
        elif path == "/diagnostics":
            await self._send_page(writer, pages.diagnostics())
        elif path == "/api/report":
            await self._send(writer, 200, "text/plain; charset=utf-8",
                             self._report().encode("utf-8"))
        elif path == "/settings":
            await self._send_page(writer, pages.settings())
        elif path == "/gallery":
            await self._gallery(writer, query)
        elif path.startswith("/gallery/"):
            await self._file(writer, url_decode(path[9:]))
        elif path.startswith("/play/"):
            await self._play(writer, url_decode(path[6:]))
        elif path == "/mjpeg":
            await self._live(writer)
        elif path == "/capture":
            await self._send(writer, 200, "image/jpeg", await self._frame())
        elif path == "/api/status":
            data = self.status() if self.status else {}
            data["recording"] = (self.recorder.get_status() if self.recorder
                                 else {"is_recording": False})
            await self._send_json(writer, data)
        elif path == "/api/config":
            data = self.config.as_dict()
            del data["auth"]
            for key in _SECRETS:
                node = data
                parts = key.split(".")
                for part in parts[:-1]:
                    node = node[part]
                node[parts[-1]] = ""
            await self._send_json(writer, data)
        elif path == "/api/scan":
            await self._send_json(writer, {"networks": self._scan()})
        else:
            raise HTTPError(404, "Not found")

    async def _post(self, writer, path, headers, body):
        path, _, query = path.partition("?")
        if path == "/api/update/file":
            if not self._authorized(headers, write=True):
                raise HTTPError(403, "Sign in again")
            await self._update_file(writer, query, body)
            return
        # A cross-site page cannot send this content type without permission.
        if not headers.get("content-type", "").startswith("application/json"):
            raise HTTPError(400, "Expected JSON")
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            raise HTTPError(400, "Bad JSON")
        if path == "/api/setup":
            await self._first_run(writer, data)
            return
        if path == "/api/auth/login":
            await self._login(writer, data)
            return
        if not self._authorized(headers, write=True):
            raise HTTPError(403, "Sign in again")
        self.last_activity = ticks_ms()
        handlers = {
            "/api/snap": self._snap, "/api/led": self._set_led,
            "/api/video/start": self._record_start,
            "/api/video/stop": self._record_stop, "/api/delete": self._delete,
            "/api/settings": self._save_settings, "/api/password": self._password,
            "/api/test-notify": self._test, "/api/reboot": self._restart,
            "/api/ring": self._ring, "/api/backup": self._backup,
            "/api/restore": self._restore, "/api/crash/clear": self._clear_crash, "/api/update/begin": self._update_begin,
            "/api/update/apply": self._update_apply,
        }
        if path == "/api/auth/logout":
            self.auth.logout(AuthManager.cookie_value(
                headers.get("cookie", ""), "esp32cam_session"))
            await self._send_json(writer, {"status": "ok"}, extra=[
                "Set-Cookie: esp32cam_session=; Path=/; Max-Age=0",
                "Set-Cookie: esp32cam_csrf=; Path=/; Max-Age=0"])
        elif path in handlers:
            await handlers[path](writer, data)
        else:
            raise HTTPError(404, "Not found")

    # ------------------------------------------------------------- accounts
    async def _session(self, writer, payload=None):
        token, csrf = self.auth.create_session()
        data = {"status": "ok"}
        data.update(payload or {})
        await self._send_json(writer, data, extra=[
            "Set-Cookie: esp32cam_session=%s; Path=/; HttpOnly; SameSite=Strict" % token,
            "Set-Cookie: esp32cam_csrf=%s; Path=/; SameSite=Strict" % csrf])

    async def _first_run(self, writer, data):
        async with self._password_lock:
            if self.auth.is_configured() or self.config.corrupt:
                raise HTTPError(403, "This camera is already set up")
            password = data.get("password")
            ssid = data.get("ssid") or ""
            mode = data.get("mode") or "web"
            if mode not in ("web", "motion") + HEADLESS_MODES:
                raise HTTPError(400, "Unknown mode")
            if mode in ("doorbell", "tank_monitor") and not ssid:
                raise HTTPError(400, "That mode needs a Wi-Fi network")
            previous = self.config.as_dict()["auth"]
            try:
                await self.auth.setup_password(password)
                changes = {"app.mode": mode, "wifi.mode": "sta" if ssid else "ap"}
                if mode == "motion":
                    changes["app.mode"] = "web"
                    changes["motion.enabled"] = True
                if ssid:
                    changes["wifi.sta.ssid"] = ssid
                    changes["wifi.sta.password"] = data.get("wifi_password") or ""
                self.config.update(changes)
            except Exception as e:
                self.config.set("auth", previous)
                raise HTTPError(400, str(e))
        restart = bool(ssid) or mode != "web"  # motion starts after restart too
        hostname = self.config.get("wifi.sta.hostname", "esp32cam")
        await self._session(writer, {"restart": restart, "hostname": hostname})
        if restart:
            self._restart_soon()

    async def _login(self, writer, data):
        async with self._password_lock:
            if self.auth.locked:
                raise HTTPError(401, "Too many tries. Wait a minute.")
            if not await self.auth.verify_password(data.get("password")):
                raise HTTPError(401, "Wrong password")
        await self._session(writer)

    async def _password(self, writer, data):
        async with self._password_lock:
            if not await self.auth.verify_password(data.get("current")):
                raise HTTPError(401, "Current password is wrong")
            previous = self.config.as_dict()["auth"]
            try:
                await self.auth.setup_password(data.get("new"))
                self.config.save()
            except Exception as e:
                self.config.set("auth", previous)
                raise HTTPError(400, str(e))
        await self._session(writer)

    # -------------------------------------------------------------- actions
    async def _frame(self):
        if not self.broker:
            raise HTTPError(503, "Camera not available")
        flash = self.led is not None and self.led.should_flash_on_capture()
        if flash:
            self.led.on()
        try:
            jpeg = await self.broker.capture(fresh=True)
        finally:
            if flash:
                self.led.off()
        if not jpeg:
            raise HTTPError(503, "Capture failed")
        return jpeg

    def _card(self):
        if not self.sd or not self.sd.mount():
            raise HTTPError(503, "No SD card")
        return self.sd

    async def _snap(self, writer, data):
        card = self._card()
        name = card.save_image(await self._frame(), "snapshot")
        if not name:
            raise HTTPError(500, "Could not save. Is the card full?")
        await self._send_json(writer, {"status": "ok", "file": name})

    async def _set_led(self, writer, data):
        if not self.led or not self.led.is_available():
            raise HTTPError(503, "No light")
        action = data.get("action")
        if action == "toggle":
            self.led.toggle()
        elif action in ("on", "off"):
            getattr(self.led, action)()
        else:
            raise HTTPError(400, "Unknown action")
        await self._send_json(writer, {"status": "ok", "on": self.led.is_on()})

    async def _record_start(self, writer, data):
        if not self.recorder:
            raise HTTPError(503, "Recording not available")
        try:
            fps = int(data.get("fps", 5))
            seconds = int(data.get("duration", 300))
        except (TypeError, ValueError):
            raise HTTPError(400, "Bad number")
        await self._send_json(writer, await self.recorder.start(fps, seconds))

    async def _record_stop(self, writer, data):
        if not self.recorder:
            raise HTTPError(503, "Recording not available")
        await self._send_json(writer, await self.recorder.stop())

    async def _delete(self, writer, data):
        card = self._card()
        busy = (self.recorder.filename
                if self.recorder and self.recorder.is_recording else None)
        if data.get("all") is True:
            names = card.list_images()
        else:
            names = [self._safe_name(data.get("name"))]
        deleted = 0
        for name in names:
            if name == busy:
                continue
            try:
                os.remove(card.get_image_path(name))
                deleted += 1
            except OSError:
                pass
        await self._send_json(writer, {"status": "ok", "deleted": deleted})

    async def _save_settings(self, writer, data):
        changes = data.get("changes")
        if not isinstance(changes, dict):
            raise HTTPError(400, "Nothing to save")
        new_network = ("wifi.sta.ssid" in changes and
                       changes["wifi.sta.ssid"] != self.config.get("wifi.sta.ssid"))
        if new_network:
            changes.setdefault("wifi.sta.password", "")
        clean = {}
        for key, value in changes.items():
            if key.split(".")[0] == "auth" or key.split(".")[0] not in DEFAULTS:
                raise HTTPError(400, "Unknown setting: %s" % key)
            if key in _SECRETS and value == "" and not (
                    new_network and key == "wifi.sta.password"):
                continue
            clean[key] = value
        try:
            self.config.update(clean)
        except Exception as e:
            raise HTTPError(400, str(e))
        await self._send_json(writer, {"status": "ok"})
        if data.get("restart"):
            self._restart_soon()

    async def _test(self, writer, data):
        if not self.sentry:
            raise HTTPError(503, "Not available")
        message = await self.sentry.alerts.test(await self._frame())
        await self._send_json(writer, {"status": "ok", "message": message})

    async def _ring(self, writer, data):
        if not self.sentry:
            raise HTTPError(503, "Not available")
        if not await self.sentry.ring():
            raise HTTPError(409, "Rang a moment ago")
        await self._send_json(writer, {"status": "ok"})

    # ------------------------------------------------- reports and backups
    def _report(self):
        facts = [("Camera", "ok" if self.broker else "NOT AVAILABLE")]
        if self.sentry:
            facts.append(("JPEG decoder", "yes" if self.sentry.detector.precise else "no"))
            facts.append(("Motion score now", round(self.sentry.score, 1)))
            for channel, result in self.sentry.alerts.last_result.items():
                facts.append(("Last " + channel, result))
        return report.build(self.config, self.status() if self.status else {}, facts)

    async def _backup(self, writer, data):
        include = data.get("secrets") is True
        if include:  # a stolen session must not be enough to read passwords
            async with self._password_lock:
                if not await self.auth.verify_password(data.get("password")):
                    raise HTTPError(401, "Enter your password to include passwords")
        settings = self.config.as_dict()
        del settings["auth"]
        if not include:
            for key in _SECRETS:
                section, name = key.rsplit(".", 1)
                node = settings
                for part in section.split("."):
                    node = node[part]
                node[name] = ""
        await self._send_json(writer, {"status": "ok", "settings": settings})

    async def _restore(self, writer, data):
        if not isinstance(data.get("settings"), dict):
            raise HTTPError(400, "Not a settings backup")
        try:
            skipped = self.config.restore(data["settings"])
        except Exception as e:
            raise HTTPError(400, str(e))
        await self._send_json(writer, {"status": "ok", "skipped": skipped})
        self._restart_soon()

    async def _clear_crash(self, writer, data):
        try:
            os.remove("/crash.log")
        except OSError:
            pass
        await self._send_json(writer, {"status": "ok"})

    # -------------------------------------------------------------- updates
    def _update_allowed(self):
        if not self.config.get("httpd.allow_update"):
            raise HTTPError(403, "Browser updates are turned off")

    async def _update_begin(self, writer, data):
        self._update_allowed()
        async with self._password_lock:
            if not await self.auth.verify_password(data.get("password")):
                raise HTTPError(401, "Wrong password")
        try:
            update.begin()
        except OSError as e:
            raise HTTPError(500, "No room for the update: %s" % e)
        self._update_until = ticks_ms()
        await self._send_json(writer, {"status": "ok"})

    def _update_open(self):
        self._update_allowed()
        if (self._update_until == 0
                or ticks_diff(ticks_ms(), self._update_until) > 300000):
            raise HTTPError(403, "Start the update again")

    async def _update_file(self, writer, query, body):
        self._update_open()
        if not query.startswith("path="):
            raise HTTPError(400, "No file name")
        try:
            update.add_file(url_decode(query[5:]), body)
        except ValueError as e:
            raise HTTPError(400, str(e))
        except OSError as e:
            raise HTTPError(500, "Could not write: %s" % e)
        await self._send_json(writer, {"status": "ok"})

    async def _update_apply(self, writer, data):
        self._update_open()
        try:
            update.apply()
        except (ValueError, OSError) as e:
            raise HTTPError(400, str(e))
        self._update_until = 0
        await self._send_json(writer, {"status": "ok"})
        self._restart_soon()

    async def _restart(self, writer, data):
        await self._send_json(writer, {"status": "ok"})
        self._restart_soon()

    def _restart_soon(self):
        async def later():
            await asyncio.sleep(1.5)  # let the reply reach the browser
            if self.recorder and self.recorder.is_recording:
                await self.recorder.stop()
            self.reboot()
        asyncio.create_task(later())

    def _scan(self):
        return self.wifi.scan() if self.wifi else []

    # -------------------------------------------------------- video, gallery
    async def _multipart(self, writer, frames, delay):
        if self.streams >= self.max_streams:
            raise HTTPError(503, "Too many viewers. Close another tab.")
        self.streams += 1
        try:
            writer.write(b"HTTP/1.0 200 OK\r\nCache-Control: no-store\r\n"
                         b"Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n")
            misses = 0
            while misses < 50:
                jpeg = await frames()
                if jpeg is False:
                    break
                if not jpeg:
                    misses += 1
                    await asyncio.sleep(0.1)
                    continue
                misses = 0
                writer.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                             b"Content-Length: %d\r\n\r\n" % len(jpeg))
                writer.write(jpeg)
                writer.write(b"\r\n")
                await asyncio.wait_for(writer.drain(), self.timeout)
                self.last_activity = ticks_ms()
                await asyncio.sleep(delay)
        except (OSError, asyncio.TimeoutError):
            pass  # viewer closed the tab
        finally:
            self.streams -= 1

    async def _live(self, writer):
        if not self.broker:
            raise HTTPError(503, "Camera not available")
        await self._multipart(writer, self.broker.capture, 0.05)

    async def _play(self, writer, name):
        name = self._safe_name(name)
        if not name.endswith(".mjpeg"):
            raise HTTPError(400, "Not a recording")
        card = self._card()
        try:
            fps = int(name.rsplit("_", 1)[1].split("fps")[0])
        except (ValueError, IndexError):
            fps = 5
        try:
            handle = open(card.get_image_path(name), "rb")
        except OSError:
            raise HTTPError(404, "No such file")
        source = iter_frames(handle)

        async def next_frame():
            return next(source, False)

        try:
            await self._multipart(writer, next_frame, 1 / max(1, fps))
        finally:
            handle.close()

    def _safe_name(self, name):
        if (not isinstance(name, str) or not is_capture(name) or "/" in name
                or "\\" in name or ".." in name):
            raise HTTPError(400, "Bad file name")
        return name

    async def _gallery(self, writer, query):
        card = self._card()
        page = 0
        if query.startswith("page="):
            try:
                page = max(0, int(query[5:]))
            except ValueError:
                pass
        names = card.list_images(limit=25, offset=page * 24)
        await self._send_page(writer, pages.gallery(names[:24], page, len(names) > 24))

    async def _file(self, writer, name):
        name = self._safe_name(name)
        path = self._card().get_image_path(name)
        try:
            size = os.stat(path)[6]
        except OSError:
            raise HTTPError(404, "No such file")
        kind = "video/x-motion-jpeg" if name.endswith(".mjpeg") else "image/jpeg"
        writer.write(("HTTP/1.0 200 OK\r\nContent-Type: %s\r\n"
                      "Content-Length: %d\r\nCache-Control: private, max-age=3600\r\n\r\n"
                      % (kind, size)).encode())
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(2048)
                if not chunk:
                    break
                writer.write(chunk)
                await asyncio.wait_for(writer.drain(), self.timeout)

    # -------------------------------------------------------------- replies
    async def _send(self, writer, status, kind, body, extra=()):
        head = ("HTTP/1.0 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
                "X-Frame-Options: DENY\r\n" % (status, _STATUS.get(status, "Error"),
                                               kind, len(body)))
        for line in extra:
            head += line + "\r\n"
        try:
            writer.write((head + "\r\n").encode())
            writer.write(body)
            await asyncio.wait_for(writer.drain(), self.timeout)
        except (OSError, asyncio.TimeoutError):
            pass

    async def _send_page(self, writer, html):
        await self._send(writer, 200, "text/html; charset=utf-8", html.encode("utf-8"))

    async def _send_json(self, writer, data, status=200, extra=()):
        await self._send(writer, status, "application/json",
                         json.dumps(data).encode("utf-8"), extra)
