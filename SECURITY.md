# Security

Use this camera on a network you trust. **Do not forward a port to it from
the internet**; use a VPN for remote access.

## What is protected

- One web server for every mode, including crash recovery. Live view, photos,
  gallery, settings and actions all need the administrator password.
- Passwords are stored as salted PBKDF2-HMAC-SHA256.
- HttpOnly, SameSite=Strict session cookies, CSRF tokens on changes, and a
  one-minute lockout after five failed sign-ins.
- Stored passwords and the hash are never sent to the browser.
- Request sizes are bounded and slow clients are dropped.
- Browser updates need a session and the password again, and only replace
  Python files under `apps/` and `lib/esp32cam/`.

## Limits

- **Plain HTTP.** Passwords and video are visible to anyone who can see your
  network traffic.
- **First run is open.** Until a password is set, whoever reaches the camera
  first can claim it. The setup network is open, and the Wi-Fi password you
  type crosses it unencrypted. Set up promptly. You can set
  `wifi.ap.password` beforehand.
- **2000 PBKDF2 rounds** (1.2 used 20000), because pure Python on an ESP32 is
  slow. Someone who reads the flash can guess weak passwords quickly. Use a
  long, unique one.
- The lockout is shared, so someone on the network can delay your sign-in.
- TLS for webhook and MQTT is encrypted but does not verify the server's
  certificate.
- Secrets in `config.json` are stored as plain text on the device.
- Anyone with physical access can read or erase everything.
- **Browser updates install code**, and travel over plain HTTP. They are not
  signed, on purpose: owners can run their own versions. Only upload zips you trust, or turn `httpd.allow_update` off.
- Anyone who knows your ntfy topic can read its alerts, photos included. Use a
  long random topic, an access token or your own server. Alert photos go to the
  services you enable.
- Alerts waiting to be sent are stored on the SD card.
- A settings backup that includes passwords is a plain text file. A report from
  the Diagnostics page hides configured names and keys, but cannot recognise
  everything.
