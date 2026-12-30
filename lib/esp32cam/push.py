"""
Non-blocking delivery to a webhook, ntfy or Telegram. Photos are sent in
small pieces. TLS is encrypted but the server certificate is NOT verified.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
try:
    import binascii
except ImportError:
    import ubinascii as binascii
import json

from .log import get_logger
from .utils import parse_url

log = get_logger("push")

_CHUNK = 3 * 1024  # multiple of 3 so base64 pieces join cleanly


def _tls():
    import ssl
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:  # CPython needs this first; not every MicroPython has it
        context.check_hostname = False
    except AttributeError:
        pass
    context.verify_mode = ssl.CERT_NONE  # no CA bundle on the device
    return context


def _length(part):
    if isinstance(part, tuple):  # ("base64", data)
        return (len(part[1]) + 2) // 3 * 4
    return len(part)


async def _exchange(method, url, headers, parts):
    scheme, host, port, path = url
    if scheme == "https":
        reader, writer = await asyncio.open_connection(
            host, port, ssl=_tls(), server_hostname=host)
    else:
        reader, writer = await asyncio.open_connection(host, port)
    try:
        if port not in (80, 443):
            host = "%s:%d" % (host, port)
        head = "%s %s HTTP/1.1\r\nHost: %s\r\nContent-Length: %d\r\nConnection: close\r\n" % (
            method, path, host, sum([_length(p) for p in parts]))
        for name, value in headers:
            head += "%s: %s\r\n" % (name, value)
        writer.write((head + "\r\n").encode())
        for part in parts:
            encode = isinstance(part, tuple)
            view = memoryview(part[1] if encode else part)
            for i in range(0, len(view), _CHUNK):
                piece = view[i:i + _CHUNK]
                writer.write(binascii.b2a_base64(piece)[:-1] if encode else piece)
                await writer.drain()
        status = (await reader.readline()).split()
        return len(status) > 1 and status[1].startswith(b"2"), status[1:2]
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def request(method, url, headers, parts, timeout=15):
    """True on a 2xx reply. Never raises; never logs the path (it can hold a token)."""
    parsed = parse_url(url)
    if parsed is None:
        log.error("Invalid address")
        return False
    try:
        ok, status = await asyncio.wait_for(
            _exchange(method, parsed, headers, parts), timeout)
        if not ok:
            log.warning("%s answered %s", parsed[1], status)
        return ok
    except Exception as e:
        log.warning("Could not reach %s: %r", parsed[1], e)
        return False


async def webhook(cfg, payload, photo):
    parts = [json.dumps(payload).encode("utf-8")]
    if photo:
        parts = [parts[0][:-1] + b', "image_base64": "', ("base64", photo), b'"}']
    return await request("POST", cfg.get("webhook.url"),
                         [("Content-Type", "application/json")], parts,
                         cfg.get("webhook.timeout", 10))


async def ntfy(cfg, title, message, photo, link="", quiet=False):
    url = cfg.get("ntfy.url").rstrip("/") + "/" + cfg.get("ntfy.topic")
    headers = [("Title", title), ("Priority", "low" if quiet else "high")]
    if link:
        headers.append(("Click", link))
    if cfg.get("ntfy.token"):
        headers.append(("Authorization", "Bearer " + cfg.get("ntfy.token")))
    if photo:
        headers += [("Filename", "photo.jpg"), ("Message", message)]
    return await request("PUT", url, headers, [photo or message.encode("utf-8")])


async def telegram(cfg, caption, photo, quiet=False):
    base = "https://api.telegram.org/bot%s/" % cfg.get("telegram.token")
    chat = cfg.get("telegram.chat_id")
    if not photo:
        body = {"chat_id": chat, "text": caption, "disable_notification": quiet}
        return await request("POST", base + "sendMessage",
                             [("Content-Type", "application/json")],
                             [json.dumps(body).encode("utf-8")])
    mark = "esp32camPhoto7d1f"
    field = '--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
    head = (field % (mark, "chat_id", chat) + field % (mark, "caption", caption))
    if quiet:
        head += field % (mark, "disable_notification", "true")
    head += ('--%s\r\nContent-Disposition: form-data; name="photo"; '
             'filename="photo.jpg"\r\nContent-Type: image/jpeg\r\n\r\n' % mark)
    return await request(
        "POST", base + "sendPhoto",
        [("Content-Type", "multipart/form-data; boundary=" + mark)],
        [head.encode("utf-8"), photo, ("\r\n--%s--\r\n" % mark).encode()])
