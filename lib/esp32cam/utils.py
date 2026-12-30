"""
Small helpers.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
from .log import get_logger

log = get_logger("utils")


def parse_url(url):
    """
    Parse an http(s) URL into (scheme, host, port, path).

    Returns None for anything that is not a well-formed http/https URL.
    """
    if "://" not in url:
        return None
    scheme, url_part = url.split("://", 1)
    scheme = scheme.lower()
    if scheme not in ("http", "https") or not url_part:
        return None

    if "/" in url_part:
        host_part, path = url_part.split("/", 1)
        path = "/" + path
    else:
        host_part = url_part
        path = "/"

    if host_part.startswith("["):  # IPv6 literal (not supported on device)
        return None

    if ":" in host_part:
        host, _, port_str = host_part.rpartition(":")
        if not host or not port_str.isdigit():
            return None
        port = int(port_str)
    else:
        host = host_part
        port = 443 if scheme == "https" else 80

    if not host:
        return None
    return scheme, host, port, path
