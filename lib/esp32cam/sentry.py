"""
What the always-on camera watches for while it serves web pages: the doorbell
button and motion.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from .alerts import in_hours
from .compat import ticks_ms, ticks_diff
from .log import get_logger
from .vision import Detector

log = get_logger("sentry")

DEFAULT_BUTTON_PIN = 13  # free while the SD card runs in 1-bit mode
_DARK = 50               # mean brightness (0-255) below which "auto" lights up


class Sentry:
    def __init__(self, cfg, broker, alerts, led=None, recorder=None):
        self.cfg = cfg
        self.broker = broker
        self.alerts = alerts
        self.led = led
        self.recorder = recorder
        self.detector = Detector(cfg.get("camera.frame_size"))
        self.score = 0.0
        self.peak = 0.0
        self._last_ring = None
        self._last_motion = None
        self._watch_until = None
        self._pressed = False
        self._busy = False
        self._light = False

    @property
    def armed(self):
        return self.cfg.get("motion.enabled")

    def watch(self):
        """The Motion page is open: keep scoring even when not armed."""
        self._watch_until = ticks_ms()

    def _cooling(self, last, seconds):
        return last is not None and ticks_diff(ticks_ms(), last) < seconds * 1000

    # ------------------------------------------------------------ doorbell
    def _needs_light(self):
        choice = self.cfg.get("doorbell.light")
        if choice != "auto":
            return choice == "on"
        if self.detector.brightness is not None:
            return self.detector.brightness < _DARK
        return in_hours("19-7")

    async def ring(self):
        """Take a burst of photos and raise a "ring" alert."""
        if self._cooling(self._last_ring, self.cfg.get("doorbell.cooldown_seconds")):
            return False
        self._last_ring = ticks_ms()
        self._busy = True
        photos = []
        was_on = self.led is not None and self.led.is_on()
        try:
            if self.broker:
                if self.detector.precise:
                    frame = await self.broker.capture(fresh=True)
                    if frame:
                        self.detector.update(frame)  # measure the light now
                if self.led and self._needs_light():
                    self.led.on()
                    await asyncio.sleep(0.4)  # let the exposure settle
                for n in range(self.cfg.get("doorbell.burst")):
                    frame = await self.broker.capture(fresh=n == 0)
                    if frame:
                        photos.append(frame)
                    await asyncio.sleep(0.3)
        finally:
            if self.led and not was_on:
                self.led.off()
            self.detector.reset()
            self._busy = False
        self.alerts.emit("ring", photos,
                         quiet=in_hours(self.cfg.get("doorbell.quiet_hours")))
        return True

    async def button_loop(self):
        import machine
        number = self.cfg.get("doorbell.wake_gpio")
        if number is None:
            number = DEFAULT_BUTTON_PIN
        pin = machine.Pin(number, machine.Pin.IN, machine.Pin.PULL_UP)

        def pressed(_):
            self._pressed = True

        try:  # an interrupt catches presses made while something else blocks
            pin.irq(trigger=machine.Pin.IRQ_FALLING, handler=pressed)
        except Exception as e:
            log.warning("No button interrupt: %s", e)
        log.info("Doorbell button on GPIO %d", number)
        was_down = False
        while True:
            down = not pin.value()
            if self._pressed or (down and not was_down):
                self._pressed = False
                log.info("Ring")
                try:
                    await self.ring()
                except Exception as e:
                    log.error("Ring failed: %r", e)
            was_down = down
            await asyncio.sleep(0.05)

    # -------------------------------------------------------------- motion
    async def check_motion(self):
        """Score one frame; raise an alert if it qualifies."""
        watching = (self._watch_until is not None
                    and ticks_diff(ticks_ms(), self._watch_until) < 5000)
        if self._busy or not self.broker or not (self.armed or watching):
            self.detector.reset()
            return False
        light = self.led is not None and self.led.is_on()
        if light != self._light:  # switching the light is not motion
            self._light = light
            self.detector.reset()
        frame = await self.broker.capture()
        if not frame:
            return False
        self.score = self.detector.update(frame, self.cfg.get("motion.ignore"))
        hours = self.cfg.get("motion.hours")
        if (not self.armed or self.score < self.cfg.get("motion.threshold")
                or self._cooling(self._last_motion, self.cfg.get("motion.cooldown_seconds"))
                or (hours and not in_hours(hours))):
            return False
        log.info("Motion (score %.1f)", self.score)
        self._last_motion = ticks_ms()
        self.alerts.motion_state(True)
        self.alerts.emit("motion", [frame], {"score": round(self.score, 1)})
        seconds = self.cfg.get("motion.clip_seconds")
        if seconds and self.recorder and not self.recorder.is_recording:
            await self.recorder.start(fps=3, duration=seconds)
        return True

    async def motion_loop(self):
        was_alert = False
        while True:
            try:
                if await self.check_motion():
                    was_alert = True
                elif was_alert and not self._cooling(
                        self._last_motion, self.cfg.get("motion.cooldown_seconds")):
                    self.alerts.motion_state(False)
                    was_alert = False
            except Exception as e:
                log.error("Motion check failed: %r", e)
            await asyncio.sleep(self.cfg.get("motion.check_interval_ms") / 1000)

    async def delivery_loop(self):
        wait = waited = 0
        while True:
            await asyncio.sleep(1)
            waited += 1
            if waited < wait and not self.alerts.fresh:
                continue  # backing off, and nothing new to send
            waited = 0
            try:
                wait = 1 if await self.alerts.flush() else 60
            except Exception as e:
                log.error("Delivery failed: %r", e)
                wait = 60
