# ESP32-CAM Suite

Turn an AI-Thinker ESP32-CAM into a web camera, motion alarm, doorbell,
timelapse or tank monitor. Everything on the device is MicroPython (on a
firmware that includes the camera driver).

**Status: early release.** The host tests pass; testing on real hardware is
still in progress. See [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Start in four steps

1. Flash the camera firmware ([INSTALL.md](INSTALL.md)).
2. Copy the code:
   ```bash
   mpremote fs cp -r lib apps boot.py main.py :
   mpremote reset
   ```
3. On your phone, join the Wi-Fi network `ESP32CAM-Setup`. The setup page
   should open by itself; if not, go to `http://192.168.4.1`.
4. Choose a password, pick your Wi-Fi network and a mode. Then open
   `http://esp32cam.local`.

No config file to edit.

## What it does

| Mode | Behaviour |
|---|---|
| Web camera | Live view, photos, video, gallery, settings, optional motion alerts while you watch |
| Doorbell (USB) | All of the above plus a button: burst of photos, phone alert, chime |
| Doorbell (battery) | Sleeps until the button is pressed, takes photos, sends them |
| Timelapse | A photo every N seconds |
| Tank monitor | A periodic photo plus optional ultrasonic distance |

Alerts go to the SD card, ntfy or Telegram on your phone, a webhook, and MQTT
with Home Assistant discovery. If the network is down they are kept and sent
later.

![Camera](docs/screenshots/camera.png) ![Motion](docs/screenshots/motion.png)

*Screenshots use a simulated camera picture.*

## Doorbell

Wire a button from IO13 to GND:

![Wiring](docs/wiring-doorbell.svg)

In Settings choose the Doorbell mode, then set up ntfy: install the ntfy app,
subscribe to a long, random topic name and enter the same name. Use "Test the
doorbell" to check it.

**Changing settings in a mode that sleeps:** press RST and, while the
light is on, connect IO0 to GND (or press IO0 on the programmer board). The
web page opens and the camera returns to its job after 10 idle minutes.

**If an app crashes**, the web page opens with the error shown, protected by
your password.

## Something not working?

Settings > Diagnostics > Copy report, then open an issue and paste it. Network
names and keys are hidden, but read it before posting.

## Make it yours

It is your camera. Change anything, and upload your own version from the
browser; updates are not signed or locked to this project.

## Documentation

[INSTALL](INSTALL.md), [CONFIGURATION](CONFIGURATION.md),
[HARDWARE_SUPPORT](HARDWARE_SUPPORT.md), [SECURITY](SECURITY.md),
[ARCHITECTURE](ARCHITECTURE.md), [FILE_STRUCTURE](FILE_STRUCTURE.md),
[CONTRIBUTING](CONTRIBUTING.md), [CHANGELOG](CHANGELOG.md)

GPL-3.0-or-later, see [LICENSE](LICENSE).
