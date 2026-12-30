"""
Battery doorbell: each wake takes the photo first, then connects and delivers it.

Wake with the RST button, or set doorbell.wake_gpio to an RTC pin with a
button to ground and an external 10k pull-up (the internal pull-up is off in
deep sleep). A ring through RST is delayed about 3 seconds by the start-up
settings shortcut; a ring through the wake pin is not.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import machine

from esp32cam import get_logger
from esp32cam.compat import ticks_ms, ticks_diff, sleep_ms
from esp32cam.alerts import in_hours
from esp32cam.sleepers import Courier, init_camera, make_led

log = get_logger("doorbell")


def _sleep_until_next_ring(cfg):
    wake_gpio = cfg.get("doorbell.wake_gpio")
    if wake_gpio is not None:
        try:
            import esp32
            pin = machine.Pin(wake_gpio, machine.Pin.IN, machine.Pin.PULL_UP)
            started = ticks_ms()
            while pin.value() == 0 and ticks_diff(ticks_ms(), started) < 10000:
                sleep_ms(50)  # wait for the button to be released
            sleep_ms(200)
            esp32.wake_on_ext0(pin=pin, level=esp32.WAKEUP_ALL_LOW)
        except Exception as e:
            log.error("Wake pin failed (%s); use RST", e)
    machine.deepsleep()


def run(cfg):
    photos = []
    cam = init_camera(cfg)
    if cam:
        led = make_led(cfg)
        # No light meter here before the camera runs, so "auto" goes by the clock.
        light = cfg.get("doorbell.light")
        if light == "on" or (light == "auto" and in_hours("19-7")):
            led.on()
        first = cam.capture_fresh(warmup=3)
        photos = [first] + [cam.capture() for _ in range(cfg.get("doorbell.burst") - 1)]
        photos = [p for p in photos if p]
        led.off()
        cam.deinit()

    courier = Courier(cfg)
    courier.alerts.emit("ring", photos,
                        quiet=in_hours(cfg.get("doorbell.quiet_hours")))
    courier.deliver()  # also retries rings that could not be sent earlier
    courier.close()
    _sleep_until_next_ring(cfg)
