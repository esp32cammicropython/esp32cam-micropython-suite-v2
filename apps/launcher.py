"""
Run the configured app. If it crashes, record why and open the (password
protected) web page so it can be fixed.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import gc
import sys

from esp32cam import Config, get_logger, __version__, update, watchdog
from esp32cam.config import HEADLESS_MODES

log = get_logger("launcher")


def choose_mode(cfg):
    """The app to run. A USB-powered doorbell is the web app plus a button."""
    mode = cfg.get("app.mode", "web")
    if mode not in HEADLESS_MODES or cfg.corrupt:
        return "web"
    if mode == "doorbell" and cfg.get("doorbell.power") == "usb":
        return "web"
    if mode in ("doorbell", "tank_monitor") and not cfg.get("wifi.sta.ssid"):
        return "web"
    return mode


def settings_requested(cfg):
    """
    Modes that sleep have no web page. Press RST and then, while the light is
    on (3 seconds), connect IO0 to GND (or press the IO0 button) to open it.
    """
    import machine
    if machine.reset_cause() == machine.DEEPSLEEP_RESET:
        return False  # do not delay a doorbell ring
    from esp32cam.board import Board
    from esp32cam.compat import sleep_ms
    from esp32cam.led import LED
    led = LED(Board(cfg.get("board.variant", "ai_thinker")), cfg=cfg)
    button = machine.Pin(0, machine.Pin.IN, machine.Pin.PULL_UP)
    led.on()
    try:
        for _ in range(60):
            if not button.value():
                return True
            sleep_ms(50)
        return False
    finally:
        led.off()


def run_app(mode, cfg):
    if mode == "doorbell":
        from apps import doorbell_app as app
    elif mode == "timelapse":
        from apps import timelapse_app as app
    elif mode == "tank_monitor":
        from apps import tank_app as app
    else:
        from apps import web_app as app
    app.run(cfg)


def record_crash(error):
    try:
        with open("/crash.log", "w") as f:
            sys.print_exception(error, f)
    except Exception:
        pass


def main():
    log.info("=== ESP32-CAM Suite %s ===", __version__)
    cfg = Config()
    cfg.load()
    mode = choose_mode(cfg)
    if cfg.get("app.watchdog") or update.pending():
        watchdog.start()
    gc.collect()
    try:
        if mode != "web" and settings_requested(cfg):
            from apps import web_app
            web_app.run(cfg, idle_restart=600)
        else:
            log.info("Mode: %s", mode)
            run_app(mode, cfg)
    except Exception as e:
        log.critical("%s app crashed: %r", mode, e)
        record_crash(e)
        if update.pending():
            import machine
            machine.reset()  # boot.py puts the previous version back
        gc.collect()
        from apps import web_app
        web_app.run(cfg, idle_restart=600, safe=True,
                    notice="The %s app stopped with an error: %r" % (mode, e))
