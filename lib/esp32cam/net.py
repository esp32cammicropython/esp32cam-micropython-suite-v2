"""
Outgoing sockets, with or without TLS.

MicroPython's TLS object has read()/write() but no recv()/send(), so these
helpers accept either kind.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import socket


def connect(host, port, tls=False, timeout=10):
    """Return a connected socket. TLS is encrypted but NOT verified."""
    addr = socket.getaddrinfo(host, port)[0][-1]
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(addr)
        if tls:
            import ssl
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:  # CPython needs this first; not every MicroPython has it
                context.check_hostname = False
            except AttributeError:
                pass
            context.verify_mode = ssl.CERT_NONE  # no CA bundle on device
            sock = context.wrap_socket(sock, server_hostname=host)
    except Exception:
        sock.close()
        raise
    return sock


def send_all(sock, data):
    """Loop until every byte has been accepted."""
    send = getattr(sock, "send", None) or sock.write
    view = memoryview(data)
    while len(view):
        sent = send(view)
        if not sent:
            raise OSError("connection broken during send")
        view = view[sent:]


def recv(sock, size):
    """Up to `size` bytes."""
    read = getattr(sock, "recv", None) or sock.read
    return read(size) or b""


def read_status_line(sock):
    """First line of an HTTP reply without waiting for the whole reply."""
    if hasattr(sock, "recv"):
        return sock.recv(256)
    return sock.readline() or b""
