# Installation Guide

This guide walks through flashing the required firmware and uploading the
MicroPython files to an AI-Thinker ESP32-CAM.

## 1. Flash the required firmware

This suite **requires** the modern `cnadler86/micropython-camera-API`
firmware. Older builds (e.g. the 2022 lemariva fork) will not work - the
API differs.

Firmware project: <https://github.com/cnadler86/micropython-camera-API>
(releases contain precompiled board images; `AI_THINKER` is a supported
board, and the project targets MicroPython v1.29 / ESP-IDF 5.5.x).

### Option A: Web flasher

1. Go to <https://esp.huhn.me/>.
2. Connect the ESP32-CAM through a reliable USB-to-serial adapter
   (GPIO 0 pulled LOW puts the board into boot mode).
3. Select the AI-Thinker ESP32-CAM profile and pick the `AI_THINKER`
   `.bin` from the cnadler86 releases page.
4. Flash.

### Option B: Command line (esptool)

1. Download `firmware-ESP32_GENERIC_AI_THINKER-*.bin` from the
   [cnadler86 releases page](https://github.com/cnadler86/micropython-camera-API/releases).
2. Boot mode: hold GPIO 0 to GND, press RST, release GPIO 0.
3. Erase and flash (erase is **required** when switching firmware):

```bash
esptool.py --chip esp32 --port /dev/ttyUSB0 erase_flash

esptool.py --chip esp32 --port /dev/ttyUSB0 --baud 460800 \
  write_flash -z 0x1000 firmware-ESP32_GENERIC_AI_THINKER-*.bin
```

> The flash offset differs by board build; check the release notes of the
> exact `.bin` you downloaded if the device fails to boot.

## One-flash install (once the firmware workflow has run)

Run **Actions > Firmware** on GitHub. It builds one image with the camera
driver and this suite, and publishes a browser flasher to GitHub Pages. This
workflow has not been verified yet. Until it has, use the steps here.

## 2. Copy the code

With `mpremote` (`pip install mpremote`), from the repository folder:

```bash
mpremote fs cp -r lib apps boot.py main.py :
mpremote reset
```

**With Thonny:** press Stop to get the `>>>` prompt, choose View > Files, select
`boot.py`, `main.py`, `apps` and `lib`, then right-click > Upload to /. If the
suite is already running, first untick Settings > "Restart if the camera
hangs", or the watchdog may reboot the board during the upload.

**Upgrading from 1.2:** delete the old code first (`/apps` and
`/lib/esp32cam`). Keep `/config.json`; your settings and password still work.

## 3. Set up

1. Join `ESP32CAM-Setup` and open `http://192.168.4.1` if it does not open
   by itself.
2. Choose a password (12+ characters), your Wi-Fi network and a mode. Leave
   the network empty to use the camera as its own access point.
3. After the restart, rejoin your Wi-Fi and open `http://esp32cam.local`. If
   your device does not resolve `.local` names, find the IP address in your
   router or on the serial console.

To prepare settings in advance, copy `config.example.json` to `config.json`,
edit it and upload it too.

## Updating from the browser

Settings > Update the software > choose the release zip (GitHub's "Download
ZIP" works) and enter your password. The camera restarts. If the new version
does not start, the previous one is restored. `boot.py` and `main.py` are not
replaced this way.

**Upgrading from 2.1 or older needs USB once**, because `boot.py` changed:
delete `/apps` and `/lib/esp32cam`, then copy the code as in step 2.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `Camera did not start ... ESP_ERR_NOT_SUPPORTED` | Unplug the power for 10 seconds (RST is not enough), then reseat the camera ribbon. If it stays, the sensor may not support JPEG |
| Page says the camera did not start for another reason | Check the firmware and the camera ribbon cable |
| `ESP32CAM-Setup` appears although Wi-Fi is configured | Check the network password; it retries after 10 idle minutes |
| No SD card | Use a FAT32 card |
| Forgot the password | Over USB, delete `config.json` and `config.json.bak`, then set up again |
| Something crashed | `mpremote cat :crash.log` |
| Camera API errors | `mpremote run tools/check_camera_api.py` |
