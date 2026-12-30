"""
Tank monitor: a periodic photo, plus distance from an optional ultrasonic
sensor. GPIO 12 is a boot strap pin and a 5 V Echo output needs a divider;
see HARDWARE_SUPPORT.md before wiring.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import machine
import time

from esp32cam import get_logger
from esp32cam.sleepers import (Courier, init_camera,
                               retry_after_camera_failure, wait_seconds)

log = get_logger("tank_monitor")


def read_ultrasonic(trig_pin, echo_pin):
    try:
        trig = machine.Pin(trig_pin, machine.Pin.OUT)
        echo = machine.Pin(echo_pin, machine.Pin.IN)
        trig.value(0)
        time.sleep_us(2)
        trig.value(1)
        time.sleep_us(10)
        trig.value(0)
        timeout = 25000
        start = time.ticks_us()
        while echo.value() == 0:
            if time.ticks_diff(time.ticks_us(), start) > timeout:
                return None
        pulse_start = time.ticks_us()
        while echo.value() == 1:
            if time.ticks_diff(time.ticks_us(), pulse_start) > timeout:
                return None
        pulse_end = time.ticks_us()
        distance_cm = (time.ticks_diff(pulse_end, pulse_start) / 2) * 0.0343
        if distance_cm < 2 or distance_cm > 400:
            return None
        return round(distance_cm, 1)
    except Exception as e:
        log.error("Ultrasonic read failed: %s", e)
        return None


def run(cfg):
    courier = Courier(cfg)
    courier.connect()
    cam = init_camera(cfg)
    if not cam:
        retry_after_camera_failure(cfg)
        return

    seconds = cfg.get("tank_monitor.sleep_seconds")
    deep = cfg.get("tank_monitor.sleep_mode") == "deep"
    while True:
        try:
            distance = None
            if cfg.get("tank_monitor.use_ultrasonic"):
                distance = read_ultrasonic(cfg.get("tank_monitor.trig_pin"),
                                           cfg.get("tank_monitor.echo_pin"))
            jpeg = cam.capture_fresh(warmup=2)
            if jpeg:
                courier.alerts.emit("tank", [jpeg], {"distance_cm": distance})
                courier.deliver()
            jpeg = None
        except Exception as e:
            log.error("Cycle failed: %s", e)

        if deep:
            cam.deinit()
            courier.close()
            machine.deepsleep(seconds * 1000)
            return
        wait_seconds(seconds)
