"""
Captive-portal DNS for access-point mode: every name resolves to the camera,
so phones open the setup page by themselves. Runs as an asyncio task.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import socket

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from .log import get_logger

log = get_logger("dns")


def build_response(query, ip):
    """Answer one query, or None if it is not a normal single question."""
    if len(query) < 17 or query[4:6] != b"\x00\x01":
        return None
    end = 12
    while end < len(query) and query[end]:
        end += query[end] + 1
    end += 5  # terminating zero, QTYPE, QCLASS
    if end > len(query):
        return None
    question = query[12:end]
    is_a = question[-4:-2] == b"\x00\x01"
    header = (query[:2] + b"\x81\x80\x00\x01"
              + (b"\x00\x01" if is_a else b"\x00\x00") + b"\x00\x00\x00\x00")
    if not is_a:  # e.g. AAAA: "no such record", so the client uses IPv4
        return header + question
    return (header + question
            + b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04"
            + bytes([int(part) for part in ip.split(".")]))


async def serve(ip):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", 53))
        sock.setblocking(False)
        while True:
            try:
                data, addr = sock.recvfrom(512)
                reply = build_response(data, ip)
                if reply:
                    sock.sendto(reply, addr)
            except OSError:
                await asyncio.sleep(0.2)
    except OSError as e:
        log.warning("Captive DNS unavailable: %s", e)
    finally:
        sock.close()
