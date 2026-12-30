"""
A plain-text problem report to paste into a bug report. Names, addresses and
secrets from the settings are blanked out, but read it before posting.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import gc
import sys

from . import log, update
from .utils import parse_url
from .version import __version__

_PRIVATE = ("wifi.sta.ssid", "wifi.sta.password", "wifi.ap.password",
            "mqtt.broker", "mqtt.user", "mqtt.password", "webhook.url",
            "ntfy.topic", "ntfy.token", "ntfy.url", "telegram.token",
            "telegram.chat_id")
_PUBLIC_HOSTS = ("ntfy.sh",)


def redact(text, cfg):
    values = []
    for key in _PRIVATE:
        value = cfg.get(key) or ""
        if key.endswith(".url") and value:
            parsed = parse_url(value)
            if parsed and parsed[1] not in _PUBLIC_HOSTS:
                values.append(parsed[1])
            if key == "ntfy.url":
                continue
        values.append(value)
    # Longest first, so a URL is replaced before the host inside it.
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 3:
            text = text.replace(value, "<hidden>")
    return text


def reset_reason():
    try:
        import machine
        cause = machine.reset_cause()
        for name, label in (("PWRON_RESET", "power on"), ("HARD_RESET", "reset button"),
                            ("WDT_RESET", "watchdog"), ("DEEPSLEEP_RESET", "woke from sleep"),
                            ("SOFT_RESET", "restart")):
            if cause == getattr(machine, name, None):
                return label
        return str(cause)
    except Exception:
        return "unknown"


def crash_log(path="/crash.log"):
    try:
        with open(path) as handle:
            return handle.read(3000)
    except OSError:
        return ""


def build(cfg, status, facts, crash_path="/crash.log"):
    """`facts` is a list of (label, value) pairs from the running app."""
    implementation = sys.implementation
    lines = [
        "ESP32-CAM Suite " + __version__,
        "%s %s on %s" % (implementation.name,
                         ".".join([str(n) for n in implementation.version[:3]]),
                         getattr(implementation, "_machine", sys.platform)),
        "Last restart: " + reset_reason(),
    ]
    if update.was_rolled_back():
        lines.append("The last update did not start and was rolled back.")
    if hasattr(gc, "mem_free"):
        gc.collect()
        lines.append("Free memory: %d KB" % (gc.mem_free() // 1024))
    for label, key in (("Uptime", "uptime_str"), ("Alerts waiting", "queued")):
        if key in status:
            lines.append("%s: %s" % (label, status[key]))
    for section, key in (("wifi", "mode"), ("wifi", "rssi_str"),
                         ("sd", "mounted"), ("sd", "free_str")):
        if key in status.get(section, {}):
            lines.append("%s %s: %s" % (section, key, status[section][key]))
    for label, value in facts:
        lines.append("%s: %s" % (label, value))
    lines.append("")
    lines.append("Settings: mode=%s, size=%s, motion=%s, doorbell power=%s" % (
        cfg.get("app.mode"), cfg.get("camera.frame_size"),
        cfg.get("motion.enabled"), cfg.get("doorbell.power")))
    crash = crash_log(crash_path)
    if crash:
        lines += ["", "--- Last crash ---", crash.strip()]
    lines += ["", "--- Recent log ---"] + list(log.recent)
    return redact("\n".join(lines), cfg)
