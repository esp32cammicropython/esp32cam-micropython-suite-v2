"""
Shared parts of the modes that run without a web page (battery doorbell,
timelapse, tank monitor).

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import gc
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from . import update, watchdog
from .alerts import Alerts
from .board import Board
from .camera import Camera
from .compat import ticks_ms, ticks_diff, sleep_ms
from .led import LED
from .log import get_logger
from .netsetup import connect_station
from .sd import SDManager
from .wifi import WiFiManager

log = get_logger("sleepers")

_RETRY_MS = 300000


def init_camera(cfg):
    """Start the camera with the configured settings; None on failure."""
    cam = Camera(Board(cfg.get("board.variant", "ai_thinker")))
    try:
        gc.collect()
        cam.init(frame_size=cfg.get("camera.frame_size"),
                 quality=cfg.get("camera.quality"),
                 quality_legacy=cfg.get("camera.quality_legacy"))
        cam.apply_image_settings(cfg)
    except Exception as e:
        log.error("Camera init failed: %s", e)
        return None
    update.confirm()
    return cam


def make_led(cfg):
    return LED(Board(cfg.get("board.variant", "ai_thinker")), cfg=cfg)


def retry_after_camera_failure(cfg):
    """Blink, sleep a minute and boot again (better than hanging forever)."""
    import machine
    make_led(cfg).blink(5, 100, 100)
    machine.deepsleep(60000)


class Courier:
    """Connects when needed, then sends everything in the outbox."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.wifi = WiFiManager()
        self.sd = SDManager(cfg=cfg) if cfg.get("sd.enabled", True) else None
        self.alerts = Alerts(cfg, self.sd)
        self._last_attempt = None

    def connect(self):
        if self.wifi.is_connected():
            return True
        now = ticks_ms()
        if self._last_attempt is not None and ticks_diff(now, self._last_attempt) < _RETRY_MS:
            return False
        self._last_attempt = now
        gc.collect()
        watchdog.feed()
        return connect_station(self.cfg, self.wifi)

    def deliver(self):
        watchdog.feed()
        if self.connect() and self.alerts.channels():
            try:
                asyncio.run(self.alerts.flush())
            except Exception as e:
                log.error("Delivery failed: %r", e)

    def close(self):
        self.alerts.close()
        self.wifi.stop()
        if self.sd:
            self.sd.unmount()


def wait_seconds(seconds):
    """Sleep in short slices: feeds the watchdog and lets Ctrl-C work."""
    end = int(seconds * 1000)
    started = ticks_ms()
    while True:
        watchdog.feed()
        left = end - ticks_diff(ticks_ms(), started)
        if left <= 0:
            return
        sleep_ms(min(left, 1000))
