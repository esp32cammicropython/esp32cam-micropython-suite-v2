# Changelog

## 2.2.0

First published release of the 2.x series.

### Added
- Diagnostics page with a copyable problem report (private values hidden),
  recent log, last crash, restart reason, free memory and delivery results.
- Settings backup and restore.
- GitHub issue templates.

### Fixed
- A failing alert channel blocked all later alerts on every channel.
- A new alert could wait a minute behind a failed delivery.
- A doorbell chime could ring long after the visit, once the network returned.
  Delayed alerts now show when they happened.
- A power cut during an update or rollback could leave broken or missing code.
- A missing SD card was retried, and logged, every few seconds.
- Switching the light could count as motion.
- The clock was never set if there was no internet at start-up.
- In "Both" Wi-Fi mode, the router name of the camera could be redirected.

`boot.py` changed: install this version over USB.

## 2.1.0 (not published)

- USB doorbell mode: always on, live view, button on IO13, photo burst, light
  when dark, quiet hours, repeat-press limit, Home Assistant doorbell event.
- ntfy and Telegram alerts with photo.
- Outbox: alerts are kept and retried through outages.
- Motion detection runs alongside the live view; Motion page with live score,
  sensitivity, ignore zones, hours and video clips.
- "Save this frame" in the video player and a "Photo" label on the shutter.
- Hardware watchdog, Wi-Fi recovery, heartbeat to Home Assistant.
- Browser updates with automatic rollback.
- Firmware build workflow and browser flasher (not yet verified).
- The sleeping doorbell, timelapse and tank modes share the same alert system.
- Tank and timelapse MQTT messages now go to `<prefix>/event`.

## 2.0.0 (not published)

### Easier
- First-run page: password, Wi-Fi network list and mode in one step, opened
  automatically by phones on the setup network.
- `http://esp32cam.local` address.
- Live view, photo, record and light on one screen; videos play in the gallery.
- Settings page covers motion, timelapse, tank, MQTT, webhook and storage,
  with password change and a test alert.
- IO0 shortcut to open settings from headless modes.
- Optional removal of the oldest captures when the card fills.

### Security
- Removed the unauthenticated server that served as `streamer` mode and crash
  fallback; it also exposed the password hash.
- Removed the `httpd.expose_secrets` option.

### Fixed
- One invalid setting no longer resets all settings and the password.
- Motion detection triggered on sensor noise.
- HTTPS webhooks and MQTT TLS used methods MicroPython does not have.
- Home Assistant discovery used `str.isalnum`, missing in MicroPython, and the
  wrong topic key for cameras.
- Flash LED stayed on after start-up.
- Infrequent captures could return an old buffered frame.
- Half-hour time zones were reset to 0.
- Gallery "newest first" sorted by file type.
- Idle connections could lock out the web server.
- Saving settings overwrote the Wi-Fi mode and hostname.
- Wi-Fi signal strength always showed N/A.
- Doorbell now takes the photo before connecting.

### Changed
- `streamer`, `streamer_async`, `video` and `setup` are now all `web`.
- `motion.threshold` is a percentage; old values reset to the default.
- The tank monitor publishes to `<prefix>/event`, not `<prefix>/sensor`.
- `/sd/config.json` is no longer read.
- Passwords saved by 1.2 keep working.
