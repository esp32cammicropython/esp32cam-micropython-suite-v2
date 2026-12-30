"""
The always-on camera: live view, gallery and settings, plus motion alerts and
the USB doorbell. Also used for first-run setup and crash recovery.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from esp32cam import get_logger
from esp32cam import dns, netsetup, update, watchdog
from esp32cam.alerts import Alerts, clock_is_set
from esp32cam.battery import BatteryMonitor
from esp32cam.board import Board
from esp32cam.camera_async import AsyncCamera
from esp32cam.camera_broker import CameraBroker
from esp32cam.compat import ticks_ms, ticks_diff
from esp32cam.diagnostics import Diagnostics
from esp32cam.httpd import WebServer
from esp32cam.led import LED
from esp32cam.ntp import sync_time
from esp32cam.recorder import VideoRecorder
from esp32cam.sd import SDManager
from esp32cam.sentry import Sentry
from esp32cam.wifi import WiFiManager

log = get_logger("web")

_RECONNECT_AFTER = 30    # seconds offline before asking Wi-Fi to rejoin
_RESTART_AFTER = 600     # seconds offline before restarting


class Keeper:
    """Feeds the watchdog, repairs Wi-Fi and reports that we are alive."""

    def __init__(self, cfg, wifi, server, alerts, status, station, idle_restart):
        self.cfg, self.wifi, self.server = cfg, wifi, server
        self.alerts, self.status = alerts, status
        self.station = station          # should be joined to a network
        self.idle_restart = idle_restart
        self.offline_since = None
        self._last_beat = self._last_join = self._last_sync = ticks_ms()

    def busy(self):
        recorder = self.server.recorder
        return self.server.streams or (recorder and recorder.is_recording)

    def step(self):
        watchdog.feed()
        now = ticks_ms()
        if (self.idle_restart and not self.busy()
                and ticks_diff(now, self.server.last_activity) > self.idle_restart * 1000):
            self.server.reboot()
        if self.station:
            if self.wifi.is_connected():
                self.offline_since = None
            else:
                if self.offline_since is None:
                    self.offline_since = self._last_join = now
                if ticks_diff(now, self.offline_since) > _RESTART_AFTER * 1000:
                    self.server.reboot()  # queued alerts are on the card
                elif ticks_diff(now, self._last_join) > _RECONNECT_AFTER * 1000:
                    self._last_join = now
                    self.wifi.rejoin(self.cfg.get("wifi.sta.ssid"),
                                     self.cfg.get("wifi.sta.password"))
        if (self.station and self.offline_since is None and not clock_is_set()
                and self.cfg.get("ntp.enabled")
                and ticks_diff(now, self._last_sync) > 600000):
            self._last_sync = now
            sync_time(timezone_offset=self.cfg.get("ntp.timezone_offset"), retries=1)
        if ticks_diff(now, self._last_beat) > 60000:
            self._last_beat = now
            data = self.status()
            self.alerts.heartbeat({
                "uptime": int(data["uptime_seconds"]),
                "rssi": data["wifi"].get("rssi"),
                "queued": data["queued"]})

    async def run(self):
        while True:
            try:
                self.step()
            except Exception as e:
                log.error("Upkeep failed: %r", e)
            await asyncio.sleep(2)


async def _serve(cfg, idle_restart, notice, safe):
    led = LED(Board(cfg.get("board.variant", "ai_thinker")), cfg=cfg)
    wifi = WiFiManager()
    ap_ip, fallback = netsetup.connect(cfg, wifi)
    watchdog.feed()

    broker = None
    camera = AsyncCamera()
    try:
        await camera.init(frame_size=cfg.get("camera.frame_size"),
                          quality=cfg.get("camera.quality"),
                          quality_legacy=cfg.get("camera.quality_legacy"))
        camera.apply_image_settings(cfg)
        broker = CameraBroker(camera)
    except Exception as e:
        # Keep serving, so settings can still be changed.
        log.error("Camera unavailable: %s", e)
        notice = notice or "Camera did not start: %s" % e
        if update.pending():
            raise  # a new version that cannot use the camera is rolled back

    sd = SDManager(cfg=cfg) if cfg.get("sd.enabled", True) else None
    if sd:
        sd.mount()
    recorder = VideoRecorder(broker, sd) if broker and sd else None
    battery = BatteryMonitor(cfg)
    diagnostics = Diagnostics(wifi, cfg.get("sd.mount_point", "/sd"))

    def link():
        ip = wifi.get_ip()
        return "http://%s/" % ip if ip else ""

    alerts = Alerts(cfg, sd, link)
    sentry = Sentry(cfg, broker, alerts, led=led, recorder=recorder)

    def status():
        data = diagnostics.get_all()
        data["battery"] = battery.get_status()
        data["queued"] = alerts.queued()
        data["armed"] = sentry.armed
        data["events"] = alerts.history[:5]
        return data

    server = WebServer(cfg, broker=broker, sd=sd, recorder=recorder, led=led,
                       wifi=wifi, status=status, sentry=sentry, ap_ip=ap_ip,
                       notice=notice)
    await server.start(cfg.get("httpd.port", 80))
    if ap_ip:
        asyncio.create_task(dns.serve(ap_ip))
    if not safe:
        update.confirm()
        asyncio.create_task(sentry.motion_loop())
        if cfg.get("app.mode") == "doorbell" and cfg.get("doorbell.power") == "usb":
            asyncio.create_task(sentry.button_loop())
    asyncio.create_task(sentry.delivery_loop())
    log.info("Ready: http://%s/  (or http://%s.local/)", wifi.get_ip(),
             cfg.get("wifi.sta.hostname", "esp32cam"))
    led.blink(2, 100, 100)

    # If the home network was unreachable, or after a crash, or when opened
    # for settings from a sleeping mode: restart once nobody is using it.
    if fallback and server.auth.is_configured():
        idle_restart = idle_restart or _RESTART_AFTER
    station = ap_ip is None
    await Keeper(cfg, wifi, server, alerts, status, station, idle_restart).run()


def run(cfg, idle_restart=0, notice="", safe=False):
    asyncio.run(_serve(cfg, idle_restart, notice, safe))
