# Configuration

Use the Settings page, or put a `config.json` in the device root containing only
what differs from these defaults. A bad value resets that one setting and logs a
warning. The previous file is kept as `config.json.bak`.

The device writes the `auth.*` keys itself. Do not edit or share them.

## app

| Key | Default | Notes |
|---|---|---|
| `app.mode` | `"web"` | web, doorbell, timelapse, tank_monitor |
| `app.watchdog` | `true` | restart if hung |

## board

| Key | Default | Notes |
|---|---|---|
| `board.variant` | `"ai_thinker"` |  |

## wifi

| Key | Default | Notes |
|---|---|---|
| `wifi.mode` | `"sta"` | sta, ap or mixed |
| `wifi.sta.ssid` | `""` |  |
| `wifi.sta.password` | `""` |  |
| `wifi.sta.hostname` | `"esp32cam"` | also the .local name |
| `wifi.sta.reconnect` | `true` |  |
| `wifi.ap.ssid` | `"ESP32CAM-Setup"` |  |
| `wifi.ap.password` | `""` | empty (open) or 8-63 characters |
| `wifi.ap.channel` | `1` |  |

## camera

| Key | Default | Notes |
|---|---|---|
| `camera.frame_size` | `"SVGA"` | QQVGA to QXGA, limited by the sensor |
| `camera.quality` | `85` | 0-100, higher is better |
| `camera.quality_legacy` | `null` | old 1-63 scale, lower is better; overrides quality |
| `camera.brightness` | `0` |  |
| `camera.contrast` | `0` |  |
| `camera.saturation` | `0` |  |
| `camera.special_effect` | `0` |  |
| `camera.whitebal` | `true` |  |
| `camera.awb_gain` | `true` |  |
| `camera.wb_mode` | `0` |  |
| `camera.aec2` | `true` |  |
| `camera.aec_value` | `0` |  |
| `camera.agc_gain` | `0` |  |
| `camera.gainceiling` | `0` |  |
| `camera.bpc` | `true` |  |
| `camera.wpc` | `true` |  |
| `camera.raw_gma` | `true` |  |
| `camera.lenc` | `true` |  |
| `camera.hmirror` | `false` |  |
| `camera.vflip` | `false` |  |
| `camera.dcw` | `true` |  |
| `camera.colorbar` | `false` |  |

## led

| Key | Default | Notes |
|---|---|---|
| `led.enabled` | `true` |  |
| `led.gpio` | `4` | flash LED pin, or null |
| `led.flash_on_capture` | `false` | light on for web snapshots |

## httpd

| Key | Default | Notes |
|---|---|---|
| `httpd.allow_update` | `true` | browser updates |
| `httpd.port` | `80` |  |

## mqtt

| Key | Default | Notes |
|---|---|---|
| `mqtt.enabled` | `false` |  |
| `mqtt.broker` | `""` |  |
| `mqtt.port` | `1883` |  |
| `mqtt.client_id` | `"esp32cam"` |  |
| `mqtt.user` | `""` |  |
| `mqtt.password` | `""` |  |
| `mqtt.topic_prefix` | `"esp32cam"` |  |
| `mqtt.keepalive` | `60` |  |
| `mqtt.tls` | `false` | encrypted, certificate not verified |

## webhook

| Key | Default | Notes |
|---|---|---|
| `webhook.enabled` | `false` |  |
| `webhook.url` | `""` | http or https |
| `webhook.timeout` | `10` |  |

## sd

| Key | Default | Notes |
|---|---|---|
| `sd.enabled` | `true` |  |
| `sd.mount_point` | `"/sd"` |  |
| `sd.gallery_dir` | `"/sd/captures"` |  |
| `sd.slot` | `1` |  |
| `sd.sck` | `null` |  |
| `sd.mosi` | `null` |  |
| `sd.miso` | `null` |  |
| `sd.cs` | `null` |  |
| `sd.freq` | `20000000` |  |
| `sd.auto_delete` | `false` | delete oldest captures when space is low |
| `sd.min_free_mb` | `50` | target free space for auto_delete |

## battery

| Key | Default | Notes |
|---|---|---|
| `battery.enabled` | `false` |  |
| `battery.adc_pin` | `null` |  |
| `battery.divider_ratio` | `2.0` |  |
| `battery.min_voltage` | `3.0` |  |
| `battery.max_voltage` | `4.2` |  |
| `battery.low_threshold` | `20` |  |

## doorbell

| Key | Default | Notes |
|---|---|---|
| `doorbell.wake_gpio` | `null` | button pin; empty means 13 on USB |
| `doorbell.power` | `"usb"` | usb or battery |
| `doorbell.burst` | `3` | 1-5 photos |
| `doorbell.light` | `"auto"` | off, auto, on |
| `doorbell.cooldown_seconds` | `10` | ignore repeat presses |
| `doorbell.quiet_hours` | `""` | e.g. 22-7 |

## tank_monitor

| Key | Default | Notes |
|---|---|---|
| `tank_monitor.use_ultrasonic` | `false` |  |
| `tank_monitor.trig_pin` | `null` |  |
| `tank_monitor.echo_pin` | `null` |  |
| `tank_monitor.sleep_seconds` | `21600` |  |
| `tank_monitor.sleep_mode` | `"light"` | light (stays awake) or deep |

## ntfy

| Key | Default | Notes |
|---|---|---|
| `ntfy.enabled` | `false` |  |
| `ntfy.url` | `"https://ntfy.sh"` |  |
| `ntfy.topic` | `""` | letters, digits, - and _ |
| `ntfy.token` | `""` | only for protected topics |

## telegram

| Key | Default | Notes |
|---|---|---|
| `telegram.enabled` | `false` |  |
| `telegram.token` | `""` | from @BotFather |
| `telegram.chat_id` | `""` | where to send |

## motion

| Key | Default | Notes |
|---|---|---|
| `motion.enabled` | `false` | alerts while the web camera runs |
| `motion.ignore` | `""` | 48 zones, set on the Motion page |
| `motion.hours` | `""` | e.g. 22-7; empty is always |
| `motion.clip_seconds` | `0` | video after motion, 0-60 |
| `motion.threshold` | `5.0` | percent of the picture that must change (0.5-100) |
| `motion.cooldown_seconds` | `10` |  |
| `motion.check_interval_ms` | `500` |  |

## timelapse

| Key | Default | Notes |
|---|---|---|
| `timelapse.interval_seconds` | `300` |  |

## ntp

| Key | Default | Notes |
|---|---|---|
| `ntp.enabled` | `true` |  |
| `ntp.timezone_offset` | `0.0` | hours from UTC, fractions allowed |

