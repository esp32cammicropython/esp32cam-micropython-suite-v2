"""
Timelapse: a photo every timelapse.interval_seconds.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import gc

from esp32cam import get_logger
from esp32cam.compat import ticks_ms, ticks_diff
from esp32cam.sleepers import (Courier, init_camera,
                               retry_after_camera_failure, wait_seconds)

log = get_logger("timelapse")


def run(cfg):
    courier = Courier(cfg)
    courier.connect()  # also sets the clock
    cam = init_camera(cfg)
    if not cam:
        retry_after_camera_failure(cfg)
        return

    interval = cfg.get("timelapse.interval_seconds")
    log.info("A photo every %d seconds", interval)
    while True:
        started = ticks_ms()
        try:
            gc.collect()
            jpeg = cam.capture_fresh()
            if jpeg:
                courier.alerts.emit("timelapse", [jpeg])
                courier.deliver()
            jpeg = None
        except Exception as e:
            log.error("Timelapse error: %s", e)
        wait_seconds(interval - ticks_diff(ticks_ms(), started) / 1000)
