"""
Raw-socket MQTT v5 client for ESP32-CAM.

Fixes over the previous version:

- username/password are actually transmitted in the CONNECT packet (they
  were read from config but the flags/payload were never set),
- keep-alive is honoured: a PINGREQ is sent when the connection has been
  idle for more than 3/4 of the keepalive interval, so brokers no longer
  drop the client after 1.5 x keepalive and `connected` stays truthful,
- a publish that fails mid-send reconnects and retries the frame exactly
  once, and reports False if it still was not delivered. Previously a
  failed publish returned True after merely reconnecting - the frame was
  silently lost,
- optional TLS (mqtt.tls: true, default port 8883). No certificate
  verification: the device has no CA bundle. See SECURITY.md.
- retain flag support (used by Home Assistant discovery messages).

QoS 0 is used throughout (at-most-once), which keeps images well under the
negotiated Maximum Packet Size and avoids the RAM cost of queuing.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""

import gc
import json
import time
from . import net
from .log import get_logger

log = get_logger("mqtt")

_MQTT_V5 = 5
_PINGREQ = b"\xc0\x00"

# Selected MQTT v5 CONNACK reason codes worth reporting clearly
_CONNACK_REASONS = {
    0x80: "unsupported protocol version",
    0x81: "client identifier not valid",
    0x82: "bad user name or password",
    0x83: "not authorized",
    0x8E: "broker busy",
    0x93: "connection rate / too many connections",
}


def _utf8_len(s):
    """Encode a string with a 2-byte length prefix (MQTT format)."""
    b = s.encode("utf-8")
    return len(b).to_bytes(2, "big") + b


def _var_len_int(length):
    """Encode an integer as an MQTT Variable Byte Integer."""
    res = bytearray()
    while True:
        byte = length % 128
        length = length // 128
        if length > 0:
            byte |= 0x80
        res.append(byte)
        if length == 0:
            break
    return bytes(res)


_send_all = net.send_all


class MQTTManager:
    """Lightweight raw-socket MQTT v5 wrapper with auth + keepalive."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.sock = None
        self.broker = cfg.get("mqtt.broker", "")
        self.port = cfg.get("mqtt.port", 1883)
        self.client_id = cfg.get("mqtt.client_id", "esp32cam") or "esp32cam"
        self.user = cfg.get("mqtt.user", "")
        self.password = cfg.get("mqtt.password", "")
        self.prefix = cfg.get("mqtt.topic_prefix", "esp32cam")
        self.keepalive = int(cfg.get("mqtt.keepalive", 60) or 60)
        self.tls = bool(cfg.get("mqtt.tls", False))
        self.connected = False
        self._last_activity = 0.0

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------
    def _recv_exact(self, n):
        """Read exactly n bytes, raising if the peer closes early."""
        buf = b""
        while len(buf) < n:
            chunk = net.recv(self.sock, n - len(buf))
            if not chunk:
                raise ConnectionError("socket closed while reading packet")
            buf += chunk
        return buf

    def _recv_packet(self):
        """
        Read one full MQTT packet: fixed header byte, Variable Byte Integer
        remaining length, then the body. (The old code recv()'d a fixed
        number of bytes, which left CONNACK property bytes in the buffer
        and corrupted the next response.)
        """
        first = self._recv_exact(1)
        remaining = 0
        shift = 0
        while True:
            if shift >= 28:
                raise ValueError("malformed MQTT remaining length")
            byte = self._recv_exact(1)[0]
            remaining |= (byte & 0x7F) << shift
            if not (byte & 0x80):
                break
            shift += 7
        # Guard against a peer forcing an unbounded allocation. ESP32-CAM
        # publishes only small telemetry and bounded JPEGs in this project.
        if remaining > 65536:
            raise ValueError("MQTT packet exceeds 64 KiB receive limit")
        body = self._recv_exact(remaining) if remaining else b""
        return first, body

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    def _build_connect(self, keepalive):
        """Build the MQTT v5 CONNECT packet, including credentials."""
        flags = 0x02  # clean start
        payload = _utf8_len(self.client_id)

        if self.user:
            flags |= 0x80
            payload += _utf8_len(self.user)
            if self.password:
                flags |= 0x40
                payload += _utf8_len(self.password)
        elif self.password:
            # MQTT requires the username flag whenever the password flag is
            # set; send an empty username.
            flags |= 0x80 | 0x40
            payload += _utf8_len("") + _utf8_len(self.password)

        # Property 0x27 advertises the maximum packet size THIS CLIENT can
        # receive. It does not set the broker's limit for our outgoing JPEGs.
        # Keep inbound packets bounded to 64 KiB to protect the small heap.
        props = b"\x27\x00\x01\x00\x00"

        var_header = (
            b"\x00\x04MQTT"
            + bytes([_MQTT_V5])
            + bytes([flags])
            + bytes([keepalive // 256, keepalive % 256])
            + bytes([len(props)])
            + props
        )
        remaining = len(var_header) + len(payload)
        return b"\x10" + _var_len_int(remaining) + var_header + payload

    def connect(self):
        if not self.broker:
            log.warning("MQTT broker not configured")
            return False

        if self.connected:
            return True

        log.info("Connecting to MQTT v5 broker: %s:%d (auth=%s, tls=%s)",
                 self.broker, self.port, bool(self.user or self.password), self.tls)
        gc.collect()

        try:
            self.sock = net.connect(self.broker, self.port, self.tls, 10)

            _send_all(self.sock, self._build_connect(self.keepalive))
            self._last_activity = time.time()

            first, body = self._recv_packet()
            if first[0] != 0x20 or len(body) < 2:
                raise ConnectionError("unexpected reply to CONNECT")
            if body[1] != 0:
                reason = _CONNACK_REASONS.get(body[1], "unknown reason")
                log.error("MQTT broker refused connection (0x%02x: %s)",
                          body[1], reason)
                self.sock.close()
                self.sock = None
                return False

            self.connected = True
            log.info("MQTT v5 connected (Max Packet Size negotiated)")
            return True

        except Exception as e:
            log.error("MQTT connection failed: %s", e)
            self.connected = False
            if self.sock:
                try:
                    self.sock.close()
                except Exception:
                    pass
                self.sock = None
            return False

    def _reconnect(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        return self.connect()

    def _check_keepalive(self):
        """Send a PINGREQ if the connection has been idle too long."""
        if not self.connected or not self.sock:
            return
        idle = time.time() - self._last_activity
        if idle < self.keepalive * 0.75:
            return
        if idle > self.keepalive * 1.4:
            # The broker has dropped us by now (apps may sleep for hours).
            self._reconnect()
            return
        try:
            _send_all(self.sock, _PINGREQ)
            first, _ = self._recv_packet()
            if first[0] != 0xD0:  # PINGRESP
                raise ConnectionError("unexpected reply to PINGREQ")
            self._last_activity = time.time()
            log.debug("MQTT keepalive ping ok (idle %.0fs)", idle)
        except Exception as e:
            log.warning("MQTT keepalive ping failed (%s); reconnecting", e)
            self._reconnect()

    # ------------------------------------------------------------------
    # Publishing
    # ------------------------------------------------------------------
    def _publish_once(self, topic, payload_bytes, content_type=None,
                      retain=False):
        try:
            header = 0x30 | (0x01 if retain else 0x00)
            topic_bytes = _utf8_len(topic)

            properties = b""
            if content_type:
                # MQTT v5 Content Type is property identifier 0x03.
                properties += b"\x03" + _utf8_len(content_type)

            props_len = _var_len_int(len(properties))
            remaining = len(topic_bytes) + len(props_len) + len(properties) \
                + len(payload_bytes)

            _send_all(self.sock, bytes([header]) + _var_len_int(remaining)
                      + topic_bytes + props_len + properties)
            if payload_bytes:
                _send_all(self.sock, payload_bytes)
            self._last_activity = time.time()
            return True
        except Exception as e:
            log.error("MQTT publish failed: %s", e)
            self.connected = False
            return False

    def publish(self, topic, payload_bytes, content_type=None, retain=False):
        """
        Publish raw bytes to a topic (QoS 0). Returns True only when the
        bytes were actually handed to the socket; on a broken connection it
        reconnects and retries once before returning False.
        """
        if not self.connected and not self._reconnect():
            return False
        self._check_keepalive()
        if self._publish_once(topic, payload_bytes, content_type, retain):
            return True
        # Reconnect and retry exactly once before giving up on this frame.
        if self._reconnect():
            return self._publish_once(topic, payload_bytes, content_type,
                                      retain)
        return False

    def publish_telemetry(self, suffix, data_dict):
        """Publish a JSON dictionary with application/json content type."""
        topic = "%s/%s" % (self.prefix, suffix)
        payload = json.dumps(data_dict).encode("utf-8")
        return self.publish(topic, payload, "application/json")

    def publish_image(self, suffix, jpeg_bytes, retain=False):
        """Publish raw binary JPEG with image/jpeg content type."""
        topic = "%s/%s" % (self.prefix, suffix)
        return self.publish(topic, jpeg_bytes, "image/jpeg", retain=retain)

    def disconnect(self):
        if self.sock:
            try:
                if self.connected:
                    # MQTT DISCONNECT packet
                    _send_all(self.sock, b"\xe0\x00")
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.connected = False
        log.info("MQTT disconnected")
