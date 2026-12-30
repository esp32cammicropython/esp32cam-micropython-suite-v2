# Contributing

## Development setup

The suite targets MicroPython on the ESP32-CAM, but the parts that matter
most (config, quality mapping, MQTT packet building, page encoding) are
importable and testable on a normal CPython host - no hardware needed.

```bash
# run the host test suite (same as CI)
python -m unittest discover -s tests -v

# syntax-check everything
python -m compileall -q apps lib tools main.py boot.py
```

Tests in `tests/test_web.py` run the real web server on localhost with a fake
camera; `tests/test_apps.py` uses stand-ins for `machine` and `network`.
CPython accepts things MicroPython does not, so also try changes on a board.

## Ground rules

1. **Honest docs.** If you change behavior, update the relevant `.md`
   file in the same change. Claims like "100% reliable" or "production
   ready" are not welcome without evidence; KNOWN_ISSUES.md is the place
   for real limits.
2. **Config keys live in DEFAULTS** (`lib/esp32cam/config.py`) and in
   CONFIGURATION.md. A key that is never read anywhere is a bug - it
   confuses users (the previous release had 38 of them).
3. **Byte-safe HTTP.** Any HTML/JSON you send must get its
   `Content-Length` from the encoded bytes, never from `len(str)`.
4. **No duplicate files.** One implementation per concept; there is no
   "bkp alternate".
5. **`boot.py` is not updatable.** Keep it small, and never require a new one.
6. **One web server.** Do not add unauthenticated endpoints or a second
   server; main.py owns crash recovery.
7. **Keep the import guards** so tests run without the firmware.

## Testing on hardware

Run `mpremote run tools/check_camera_api.py`, then work through the list in
KNOWN_ISSUES.md for what you touched.

The watchdog cannot be stopped once started: after pressing Ctrl-C the board
restarts within two minutes. Set `app.watchdog` to `false` while developing.

## Pull requests

- One logical change per PR.
- CI must pass.
- Add user-visible changes to CHANGELOG.md.
