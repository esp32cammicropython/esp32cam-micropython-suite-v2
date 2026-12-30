"""Hardware watchdog: restarts a board that hangs. Stops in deep sleep."""
from .log import get_logger

log = get_logger("watchdog")

_wdt = None


def start(timeout_ms=120000):
    """Once started it cannot be stopped; feed() must be called regularly."""
    global _wdt
    try:
        import machine
        _wdt = machine.WDT(timeout=timeout_ms)
    except Exception as e:
        log.warning("No watchdog: %s", e)


def feed():
    if _wdt:
        _wdt.feed()
