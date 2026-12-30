# Architecture

`main.py` loads the settings and runs one app. On an unhandled error it writes
`/crash.log` and runs the web app with the error shown.

**Web app** (`apps/web_app.py`): one asyncio loop serving `httpd.py`, the
motion and button tasks in `sentry.py`, alert delivery, upkeep (watchdog,
Wi-Fi, heartbeat), plus captive-portal DNS in access-point mode. `camera_broker.py` serializes camera
access between viewers, snapshots and the recorder.

**Sleeping apps** (battery `doorbell`, `timelapse`, `tank`): simple loops that
share `sleepers.py`.

**Alerts** (`alerts.py`, `push.py`): every event is queued first and removed
when each channel has accepted it.

**Vision** (`vision.py`): decodes live JPEG frames small and compares them.

**Updates** (`update.py`, `boot.py`): new files are staged, swapped in and
confirmed once running; an unconfirmed version is undone at the next boot.

**Settings**: `config.DEFAULTS` and its rules are the single source of truth,
used both when loading and when saving from the browser.

**Camera**: `capture()` can return a frame buffered since the last call, so
code that captures rarely uses `capture_fresh()`.

**Sockets**: MicroPython's TLS object has no `send`/`recv`; use `net.py`.
