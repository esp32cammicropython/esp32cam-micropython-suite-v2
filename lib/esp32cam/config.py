"""
Configuration for ESP32-CAM Suite.

DEFAULTS is the single list of settings. /config.json only needs to contain
what differs from it.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""

import json
import os
from .log import get_logger

log = get_logger("config")


def _file_exists(path):
    """Check if a file exists (MicroPython-compatible)."""
    try:
        os.stat(path)
        return True
    except OSError:
        return False


HEADLESS_MODES = ("doorbell", "timelapse", "tank_monitor")
# "streamer", "streamer_async", "video" and "setup" are older names for "web".
APP_MODES = ("web",) + HEADLESS_MODES + ("motion", "streamer", "streamer_async",
                                          "video", "setup")

FRAME_SIZE_NAMES = ("QQVGA", "QCIF", "HQVGA", "QVGA", "CIF", "HVGA", "VGA",
                    "SVGA", "XGA", "HD", "SXGA", "UXGA", "FHD", "QXGA")

# Default configuration
DEFAULTS = {
    "app": {
        "mode": "web",
        "watchdog": True,         # restart if the board hangs
    },
    "board": {
        "variant": "ai_thinker",
    },
    "wifi": {
        "mode": "sta",
        "sta": {
            "ssid": "",           # empty -> first boot starts the Setup Wizard
            "password": "",
            "hostname": "esp32cam",
            "reconnect": True,
        },
        "ap": {
            "ssid": "ESP32CAM-Setup",
            "password": "",
            "channel": 1,
        },
    },
    "camera": {
        "frame_size": "SVGA",
        "quality": 85,           # 0-100, HIGHER = better (upstream scale)
        "quality_legacy": None,  # 1-63, lower = better (old firmware scale)
        "brightness": 0,
        "contrast": 0,
        "saturation": 0,
        "special_effect": 0,
        "whitebal": True,
        "awb_gain": True,
        "wb_mode": 0,
        "aec2": True,
        "aec_value": 0,
        "agc_gain": 0,
        "gainceiling": 0,
        "bpc": True,
        "wpc": True,
        "raw_gma": True,
        "lenc": True,
        "hmirror": False,
        "vflip": False,
        "dcw": True,
        "colorbar": False,
    },
    "led": {
        "enabled": True,
        "gpio": 4,
        "flash_on_capture": False,
    },
    "httpd": {
        "allow_update": True,     # install new versions from the browser
        "port": 80,
    },
    "auth": {
        "password_salt": "",
        "password_hash": "",
        "iterations": 0,          # set by the device when a password is saved
    },
    "mqtt": {
        "enabled": False,
        "broker": "",
        "port": 1883,             # 8883 when tls: true
        "client_id": "esp32cam",
        "user": "",               # actually sent in CONNECT now
        "password": "",           # actually sent in CONNECT now
        "topic_prefix": "esp32cam",
        "keepalive": 60,          # PINGREQ is sent when idle > 0.75 x keepalive
        "tls": False,             # no certificate verification (see SECURITY.md)
    },
    "webhook": {
        "enabled": False,
        "url": "",
        "timeout": 10,
    },
    "sd": {
        "enabled": True,
        "mount_point": "/sd",
        "gallery_dir": "/sd/captures",
        "slot": 1,                # SDMMC slot 1 = the AI-Thinker wiring
        "sck": None,              # optional SPI-mode pin overrides
        "mosi": None,
        "miso": None,
        "cs": None,
        "freq": 20000000,
        "auto_delete": False,     # delete oldest captures when nearly full
        "min_free_mb": 50,
    },
    "battery": {
        "enabled": False,
        "adc_pin": None,          # board-specific; GPIO13 conflicts with ADC2/Wi-Fi
        "divider_ratio": 2.0,
        "min_voltage": 3.0,
        "max_voltage": 4.2,
        "low_threshold": 20,
    },
    "doorbell": {
        "wake_gpio": None,
        "power": "usb",           # "usb": always on; "battery": sleeps
        "burst": 3,
        "light": "auto",          # "off", "auto" or "on"
        "cooldown_seconds": 10,
        "quiet_hours": "",        # alerts arrive silently
    },
    "tank_monitor": {
        "use_ultrasonic": False,
        "trig_pin": None,         # choose board-verified GPIO; GPIO12 is a strap pin
        "echo_pin": None,         # use a 3.3V-safe level shifter for 5V echo sensors
        "sleep_seconds": 21600,
        "sleep_mode": "light",
    },
    "ntfy": {
        "enabled": False,
        "url": "https://ntfy.sh",
        "topic": "",              # anyone who knows it can read it
        "token": "",
    },
    "telegram": {
        "enabled": False,
        "token": "",
        "chat_id": "",
    },
    "motion": {
        "enabled": False,
        "ignore": "",             # 8x6 zone mask, set on the Motion page
        "hours": "",              # e.g. "22-7"; empty = always
        "clip_seconds": 0,        # also record video after motion
        "threshold": 5.0,         # percent of the picture that must change
        "cooldown_seconds": 10,
        "check_interval_ms": 500,
    },
    "timelapse": {
        "interval_seconds": 300,
    },
    "ntp": {
        "enabled": True,
        "timezone_offset": 0.0,   # hours, fractions allowed (e.g. 5.5)
    },
}


class ConfigError(Exception):
    """Configuration error."""
    pass


class Config:
    """
    Configuration manager.

    Loads config from JSON file, merges with defaults, provides access.

    Usage:
        cfg = Config()
        cfg.load("/config.json")
        ssid = cfg.get("wifi.sta.ssid")
        cfg.set("wifi.sta.ssid", "MyNetwork")
        cfg.save()
    """

    def __init__(self):
        self._data = {}
        self._filepath = None
        self.corrupt = False

    def load(self, filepath=None):
        """
        Load /config.json (or `filepath`) over the defaults.

        A bad value only resets that one setting. An unreadable file falls
        back to the ".bak" copy; if both are unreadable `corrupt` is set so
        the web server refuses to let a stranger claim the device.
        """
        self._filepath = filepath or "/config.json"
        self.corrupt = False
        found = False
        for path in (self._filepath, self._filepath + ".bak"):
            if not _file_exists(path):
                continue
            found = True
            try:
                with open(path, "r") as f:
                    user_config = json.load(f)
                if not isinstance(user_config, dict):
                    raise ValueError("root must be a JSON object")
            except Exception as e:
                log.error("Cannot read %s: %s", path, e)
                continue
            log.info("Loaded %s", path)
            self._data = _deep_merge(_deep_copy(DEFAULTS), user_config)
            _repair(self._data)
            if self._data["app"]["mode"] == "motion":  # now a web-app switch
                self._data["app"]["mode"] = "web"
                self._data["motion"]["enabled"] = True
            return
        self._data = _deep_copy(DEFAULTS)
        if found:
            self.corrupt = True
            log.error("Configuration is damaged; using defaults. Fix or "
                      "delete %s over USB.", self._filepath)

    def save(self, filepath=None):
        """Write to a temporary file first, keeping the old file as .bak."""
        path = filepath or self._filepath
        if not path:
            raise ConfigError("No filepath specified")
        tmp_path = path + ".tmp"
        try:
            with open(tmp_path, "w") as f:
                json.dump(self._data, f)
            if _file_exists(path):
                if _file_exists(path + ".bak"):
                    os.remove(path + ".bak")
                os.rename(path, path + ".bak")
            os.rename(tmp_path, path)
            self.corrupt = False
        except Exception as e:
            log.error("Failed to save config: %s", e)
            raise ConfigError("Save failed: %s" % e)

    def restore(self, data):
        """
        Apply a backup made on this or another camera. Good values are saved;
        returns the names of the settings that were skipped. The password of
        this camera is never touched, and blank secrets are ignored.
        """
        changes, skipped = {}, []

        def walk(node, defaults, prefix):
            for key, value in node.items():
                path = prefix + key
                if path == "auth":
                    continue
                if key not in defaults:
                    skipped.append(path)
                elif isinstance(defaults[key], dict):
                    if isinstance(value, dict):
                        walk(value, defaults[key], path + ".")
                    else:
                        skipped.append(path)
                elif value == "" and (key == "password" or key == "token"):
                    continue
                elif _valid(path, value, defaults[key]):
                    changes[path] = value
                else:
                    skipped.append(path)

        walk(data, DEFAULTS, "")
        if not changes:
            raise ConfigError("That file has no usable settings")
        self.update(changes)
        return skipped

    def update(self, changes):
        """
        Apply {"dotted.key": value} changes and save, all or nothing.
        Raises ConfigError for an unknown key or a bad value.
        """
        for key, value in changes.items():
            default = DEFAULTS
            for part in key.split("."):
                if not isinstance(default, dict) or part not in default:
                    raise ConfigError("Unknown setting: %s" % key)
                default = default[part]
            if isinstance(default, dict) or not _valid(key, value, default):
                raise ConfigError("Invalid value for %s" % key)
        previous = self.as_dict()
        try:
            for key, value in changes.items():
                self.set(key, value)
            self.save()
        except Exception:
            self._data = previous
            raise

    def get(self, key, default=None):
        """
        Get config value by dot-notation key.

        Example: cfg.get("wifi.sta.ssid")
        """
        keys = key.split(".")
        value = self._data

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    def set(self, key, value):
        """
        Set config value by dot-notation key.

        Example: cfg.set("wifi.sta.ssid", "MyNetwork")
        """
        keys = key.split(".")
        data = self._data

        for k in keys[:-1]:
            if k not in data:
                data[k] = {}
            data = data[k]

        data[keys[-1]] = value

    def as_dict(self):
        """Return a deep copy of the configuration as a dictionary."""
        return _deep_copy(self._data)


def _number(value, low, high):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and low <= value <= high)


def _integer(value, low, high):
    return isinstance(value, int) and _number(value, low, high)


def _optional_pin(value):
    return value is None or _integer(value, 0, 39)


_RULES = {
    "app.mode": lambda v: v in APP_MODES,
    "wifi.mode": lambda v: v in ("sta", "ap", "mixed"),
    "wifi.sta.ssid": lambda v: len(v.encode()) <= 32,
    "wifi.ap.ssid": lambda v: 1 <= len(v.encode()) <= 32,
    "wifi.ap.password": lambda v: v == "" or 8 <= len(v) <= 63,
    "wifi.ap.channel": lambda v: 1 <= v <= 13,
    "camera.frame_size": lambda v: v in FRAME_SIZE_NAMES,
    "camera.quality": lambda v: _number(v, 0, 100),
    "camera.quality_legacy": lambda v: v is None or _number(v, 1, 63),
    "led.gpio": _optional_pin,
    "httpd.port": lambda v: _integer(v, 1, 65535),
    "mqtt.port": lambda v: _integer(v, 1, 65535),
    "mqtt.keepalive": lambda v: _integer(v, 10, 3600),
    "webhook.url": lambda v: v == "" or v.startswith("http://") or v.startswith("https://"),
    "webhook.timeout": lambda v: _integer(v, 1, 60),
    "sd.min_free_mb": lambda v: _integer(v, 1, 100000),
    "sd.sck": _optional_pin,
    "sd.mosi": _optional_pin,
    "sd.miso": _optional_pin,
    "sd.cs": _optional_pin,
    "battery.adc_pin": _optional_pin,
    "doorbell.wake_gpio": _optional_pin,
    "tank_monitor.trig_pin": _optional_pin,
    "tank_monitor.echo_pin": _optional_pin,
    "tank_monitor.sleep_seconds": lambda v: _integer(v, 10, 604800),
    "tank_monitor.sleep_mode": lambda v: v in ("light", "deep"),
    "motion.ignore": lambda v: v == "" or (len(v) == 48 and all(c in "01" for c in v)),
    "motion.hours": lambda v: _hours(v),
    "motion.clip_seconds": lambda v: _integer(v, 0, 60),
    "doorbell.power": lambda v: v in ("usb", "battery"),
    "doorbell.burst": lambda v: _integer(v, 1, 5),
    "doorbell.light": lambda v: v in ("off", "auto", "on"),
    "doorbell.cooldown_seconds": lambda v: _number(v, 1, 3600),
    "doorbell.quiet_hours": lambda v: _hours(v),
    "ntfy.url": lambda v: v.startswith("http://") or v.startswith("https://"),
    "ntfy.topic": lambda v: all(c.isalpha() or c.isdigit() or c in "-_" for c in v),
    "ntfy.token": lambda v: "\r" not in v and "\n" not in v,
    "telegram.token": lambda v: all(c.isalpha() or c.isdigit() or c in "-_:" for c in v),
    "motion.threshold": lambda v: _number(v, 0.5, 100),
    "motion.cooldown_seconds": lambda v: _number(v, 0, 86400),
    "motion.check_interval_ms": lambda v: _number(v, 100, 60000),
    "timelapse.interval_seconds": lambda v: _number(v, 1, 604800),
    "ntp.timezone_offset": lambda v: _number(v, -12, 14),
}


def _hours(value):
    if value == "":
        return True
    parts = value.split("-")
    return len(parts) == 2 and all(p.isdigit() and int(p) <= 24 for p in parts)


def _valid(key, value, default):
    """True when `value` has the right type and range for `key`."""
    if default is not None:
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, int):
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif isinstance(default, float):
            ok = _number(value, -1e9, 1e9)
        else:
            ok = isinstance(value, type(default))
        # led.gpio-style keys may be explicitly null.
        if not ok and not (value is None and key == "led.gpio"):
            return False
    rule = _RULES.get(key)
    try:
        return rule is None or bool(rule(value))
    except Exception:
        return False


def _repair(data, defaults=DEFAULTS, prefix=""):
    """Reset each invalid setting (and only that one) to its default."""
    for key, default in defaults.items():
        path = prefix + key
        if isinstance(default, dict):
            if not isinstance(data.get(key), dict):
                data[key] = _deep_copy(default)
            else:
                _repair(data[key], default, path + ".")
        elif not _valid(path, data.get(key), default):
            log.warning("Invalid %s; using the default", path)
            data[key] = default


def _deep_merge(base, override):
    """Deep merge override into base."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _deep_copy(obj):
    """Deep copy a dict/list structure."""
    if isinstance(obj, dict):
        return {k: _deep_copy(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_deep_copy(item) for item in obj]
    else:
        return obj
