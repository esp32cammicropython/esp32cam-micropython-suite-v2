"""
Events (ring, motion, timelapse, tank) and their delivery.

Every alert is written to an outbox first and removed only after each enabled
channel accepted it, so a Wi-Fi or server outage delays it instead of losing
it. With an SD card the outbox survives restarts.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
import json
import os
import time

from . import push, watchdog
from .ha_discovery import HADiscovery
from .log import get_logger
from .mqtt import MQTTManager

log = get_logger("alerts")

_TITLES = {"ring": "Someone is at the door", "motion": "Motion detected",
           "timelapse": "Timelapse photo", "tank": "Tank check", "test": "Test alert"}
_MAX_QUEUED = 50     # on the SD card
_MAX_IN_MEMORY = 3   # without one
_HISTORY = 20
_CHIME_FRESH = 300   # a doorbell chime older than this (seconds) is not rung


def clock_is_set():
    return time.localtime()[0] >= 2024


def in_hours(spec, hour=None):
    """True when `hour` is inside "22-7" style hours. Empty never matches."""
    if not spec:
        return False
    if hour is None:
        if not clock_is_set():
            return False
        hour = time.localtime()[3]
    start, end = [int(part) for part in spec.split("-")]
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


class Alerts:
    def __init__(self, cfg, sd=None, link=None):
        self.cfg = cfg
        self.sd = sd
        self.link = link or (lambda: "")
        self.history = []
        self._memory = []
        self._mqtt = None
        self._mqtt_retry = 0
        self._lock = asyncio.Lock()
        self._number = 0
        self.fresh = False      # a new alert arrived since the last flush
        self.last_result = {}   # channel -> "sent ..." / "failed ..."

    # ------------------------------------------------------------ channels
    def channels(self):
        cfg = self.cfg
        names = []
        if cfg.get("mqtt.enabled"):
            names.append("mqtt")  # first: it usually drives the chime
        if cfg.get("ntfy.enabled") and cfg.get("ntfy.topic"):
            names.append("ntfy")
        if cfg.get("telegram.enabled") and cfg.get("telegram.token"):
            names.append("telegram")
        if cfg.get("webhook.enabled") and cfg.get("webhook.url"):
            names.append("webhook")
        return names

    def mqtt(self):
        """The connected MQTT client, or None. Retries at most once a minute."""
        if not self.cfg.get("mqtt.enabled"):
            return None
        if self._mqtt and self._mqtt.connected:
            return self._mqtt
        if time.time() < self._mqtt_retry:
            return None
        self._mqtt_retry = time.time() + 60
        client = MQTTManager(self.cfg)
        if not client.connect():
            return None
        self._mqtt = client
        try:
            ha = HADiscovery(client, self.cfg)
            ha.publish_all()
        except Exception as e:
            log.warning("Discovery failed: %s", e)
        return client

    def heartbeat(self, data):
        client = self.mqtt()
        if client:
            client.publish_telemetry("status", data)

    def _publish(self, job, photo):
        client = self.mqtt()
        if not client:
            return False
        data = job["data"]
        ok = client.publish_telemetry("event", data)
        late = job.get("clock") and time.time() - data["timestamp"] > _CHIME_FRESH
        if data["event"] == "ring" and not late:
            ok = client.publish("%s/doorbell" % client.prefix,
                                b'{"event_type": "ring"}') and ok
        if photo:
            ok = client.publish_image("image", photo) and ok
        return ok

    def motion_state(self, on):
        client = self.mqtt()
        if client:
            client.publish("%s/motion_state" % client.prefix, b"ON" if on else b"OFF")

    async def _send(self, channel, job, photo):
        data = job["data"]
        title = _TITLES.get(data["event"], data["event"])
        text = title + " (" + data["device"] + ")"
        if job.get("clock"):  # a delayed alert must say when it happened
            text += " " + _stamp(data["timestamp"])
        if channel == "mqtt":
            return self._publish(job, photo)
        if channel == "webhook":
            return await push.webhook(self.cfg, data, photo)
        if channel == "ntfy":
            return await push.ntfy(self.cfg, title, text, photo, self.link(), job["quiet"])
        link = self.link()
        return await push.telegram(self.cfg, text + ("\n" + link if link else ""),
                                   photo, job["quiet"])

    # -------------------------------------------------------------- outbox
    def _outbox(self):
        if not self.sd or not self.sd.mount():
            return None
        folder = self.sd.mount_point + "/outbox"
        try:
            os.mkdir(folder)
        except OSError:
            pass
        return folder

    def queued(self):
        folder = self._outbox()
        names = sorted(os.listdir(folder)) if folder else []
        return len(names) + len(self._memory)

    def emit(self, kind, photos=(), extra=None, quiet=False):
        """Save the photos, note the event and queue it. Does not block on the network."""
        now = time.time()
        files = []
        if self.sd:
            for photo in photos:
                name = self.sd.save_image(photo, kind)
                if name:
                    files.append(name)
        data = {"event": kind, "timestamp": now,
                "device": self.cfg.get("wifi.sta.hostname", "esp32cam")}
        data.update(extra or {})
        self.fresh = True
        self.history.insert(0, {"event": kind, "time": _stamp(), "files": files})
        del self.history[_HISTORY:]
        pending = self.channels()
        if not pending:
            return
        # The middle of a burst is usually the best picture.
        job = {"data": data, "pending": pending, "quiet": quiet,
               "clock": clock_is_set(),
               "file": files[len(files) // 2] if files else None}
        folder = self._outbox()
        if folder:
            self._number += 1
            path = "%s/%010d-%03d.json" % (folder, int(now), self._number % 1000)
            try:
                _write(path, job)
                for old in sorted(os.listdir(folder))[:-_MAX_QUEUED]:
                    os.remove(folder + "/" + old)
                if job["file"]:
                    return
            except OSError as e:
                log.warning("Outbox not writable: %s", e)
        job["photo"] = photos[len(photos) // 2] if photos else None
        self._memory.append((job, path if folder else None))
        del self._memory[:-_MAX_IN_MEMORY]

    async def _deliver(self, job, photo, down):
        """
        Try every pending channel not in `down` (channels that already failed
        in this pass); True when nothing is left.
        """
        for channel in list(job["pending"]):
            if channel not in self.channels():
                job["pending"].remove(channel)  # switched off meanwhile
                continue
            if channel in down:
                continue
            watchdog.feed()  # a long backlog is not a hang
            try:
                ok = await self._send(channel, job, photo)
            except Exception as e:
                log.warning("%s failed: %r", channel, e)
                ok = False
            self._note(channel, ok)
            if ok:
                job["pending"].remove(channel)
            else:
                down.add(channel)
        return not job["pending"]

    def _note(self, channel, ok):
        self.last_result[channel] = "%s %s" % ("sent" if ok else "FAILED", _stamp())

    async def flush(self):
        """
        Send what is queued, oldest first. A channel that fails is left alone
        for the rest of the pass; the others carry on. True if all was sent.
        """
        async with self._lock:
            self.fresh = False
            down = set()
            done = True
            for entry in list(self._memory):
                job, path = entry
                if not await self._deliver(job, job["photo"], down):
                    done = False
                    continue
                self._memory.remove(entry)
                if path:
                    _remove(path)
            folder = self._outbox()
            if not folder:
                return done
            held = [path for _, path in self._memory]
            for name in sorted(os.listdir(folder)):
                path = folder + "/" + name
                if path in held:
                    continue
                try:
                    with open(path) as handle:
                        job = json.load(handle)
                except (OSError, ValueError):
                    _remove(path)
                    continue
                if down.issuperset(job["pending"]):
                    done = False  # nothing to try: skip reading the photo
                    continue
                photo = None
                if job.get("file"):
                    try:
                        with open(self.sd.get_image_path(job["file"]), "rb") as handle:
                            photo = handle.read()
                    except OSError:
                        pass  # deleted by the user: send the text only
                before = len(job["pending"])
                if await self._deliver(job, photo, down):
                    _remove(path)
                    continue
                done = False
                if len(job["pending"]) != before:
                    _write(path, job)  # remember which channels succeeded
            return done

    async def test(self, photo):
        """Send over every channel now and report each result."""
        job = {"data": {"event": "test", "device": self.cfg.get("wifi.sta.hostname"),
                        "timestamp": time.time()}, "quiet": False}
        results = []
        for channel in self.channels():
            ok = await self._send(channel, job, photo)
            self._note(channel, ok)
            results.append("%s %s" % (channel, "sent" if ok else "failed"))
        return ", ".join(results) or "Turn on a channel, save, then test."

    def close(self):
        if self._mqtt:
            self._mqtt.disconnect()


def _stamp(seconds=None):
    t = time.localtime() if seconds is None else time.localtime(int(seconds))
    return "%04d-%02d-%02d %02d:%02d:%02d" % (t[0], t[1], t[2], t[3], t[4], t[5])


def _write(path, job):
    with open(path, "w") as handle:
        json.dump(dict([(k, v) for k, v in job.items() if k != "photo"]), handle)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
