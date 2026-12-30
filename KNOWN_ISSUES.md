# Known issues and limits

## Not yet verified on hardware

The host tests run on CPython only. Please check on a board:

- [ ] Diagnostics report, and settings backup and restore
- [ ] Full SD card, and a power cut while running
- [ ] Fresh setup from `ESP32CAM-Setup`, the pop-up and `http://esp32cam.local`
- [ ] Sign-in time
- [ ] Live view and motion together; frame rate and memory over a day or two
- [ ] Motion page: the score reacts to movement, not to noise or lamps
      (this depends on the firmware's `jpeg` module)
- [ ] USB doorbell button on IO13, time to photo, light "when dark"
- [ ] Battery doorbell wake pin
- [ ] ntfy, Telegram, HTTPS webhook, MQTT with TLS, Home Assistant entities
- [ ] Unplug the router, ring, plug it back in: the alert arrives
- [ ] Watchdog does not restart a healthy camera
- [ ] Browser update, and rollback by uploading a deliberately broken copy
- [ ] Firmware workflow and browser flasher
- [ ] Timelapse, tank monitor, IO0 settings shortcut, SD playback

## Limits

- Doorbell: ringing with RST is about 3 seconds slower than with
  `doorbell.wake_gpio`, because of the start-up settings shortcut.
- At most two live viewers or playbacks at once.
- Video is raw MJPEG with no audio. Use the gallery's player, or convert on a
  computer: `ffmpeg -r 5 -i video.mjpeg out.mp4`.
- MQTT and the address lookup for other alerts pause the live view briefly.
- A button press during such a pause is caught by an interrupt and handled
  after it.
- Alerts waiting without an SD card are lost on restart (at most 3 are kept).
- Without network time (no internet), file dates start in the year 2000.
- Battery reading needs extra wiring; most ESP32-CAM boards have none, and
  the free ADC pins are few.
- AI-Thinker is the only supported board.
- Updates do not replace `boot.py` or `main.py`.
- No two-way audio or face recognition.
