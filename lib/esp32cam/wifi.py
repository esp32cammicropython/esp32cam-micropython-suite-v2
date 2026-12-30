"""
WiFi management for ESP32-CAM.

Defensive STA connect: clears stale state, settles, retries once in-boot.
Automatically syncs NTP time (with real timezone offset) upon successful
connection. The DHCP hostname is applied by default (the previous version
had a `set_hostname` flag that every caller left False, so the device
always showed up as "ESP32_XXXXXX").
"""

import time
import network
from .log import get_logger

log = get_logger("wifi")


class WiFiError(Exception):
    """WiFi operation error."""
    pass


class WiFiManager:
    def __init__(self):
        self._sta = network.WLAN(network.STA_IF)
        self._ap = network.WLAN(network.AP_IF)
        self._mode = None

    def start_sta(self, ssid, password, hostname="esp32cam", timeout=15,
                  reconnect=True, sync_ntp=True, ntp_offset=0,
                  preserve_ap=False):
        if not ssid:
            raise WiFiError("SSID is required for STA mode")

        log.info("Connecting to STA: %s", ssid)

        if self._ap.active() and not preserve_ap:
            self._ap.active(False)

        try:
            self._sta.disconnect()
        except Exception:
            pass

        self._sta.active(True)
        time.sleep_ms(100)

        # The hostname also enables http://<hostname>.local (mDNS).
        try:
            network.hostname(hostname)
        except Exception as e:
            log.debug("network.hostname skipped: %s", e)
            try:
                self._sta.config(dhcp_hostname=hostname)
            except Exception:
                pass

        for attempt in (1, 2):
            try:
                if password:
                    self._sta.connect(ssid, password)
                else:  # open network
                    self._sta.connect(ssid)
            except Exception as e:
                log.error("connect() attempt %d raised: %s", attempt, e)

            start_time = time.time()
            while not self._sta.isconnected():
                if time.time() - start_time > timeout:
                    break
                time.sleep_ms(500)

            if self._sta.isconnected():
                break

            log.warning("STA attempt %d failed; resetting interface", attempt)
            try:
                self._sta.disconnect()
            except Exception:
                pass
            self._sta.active(False)
            time.sleep_ms(200)
            self._sta.active(True)
            time.sleep_ms(100)

        if not self._sta.isconnected():
            log.error("STA connection failed after retries")
            self._sta.active(False)
            return False

        if reconnect:
            try:
                self._sta.config(reconnects=-1)
            except Exception:
                pass

        # --- Sync Time ---
        if sync_ntp:
            from .ntp import sync_time
            # Give the network a second to fully route before hitting NTP
            time.sleep(1)
            sync_time(timezone_offset=ntp_offset)

        self._mode = "mixed" if preserve_ap and self._ap.active() else "sta"
        log.info("STA connected. IP: %s", self._sta.ifconfig()[0])
        return True

    def start_ap(self, ssid="ESP32CAM-Setup", password="", channel=1, hidden=False):
        log.info("Starting AP: %s", ssid)

        if self._sta.isconnected():
            self._sta.disconnect()
        self._sta.active(False)

        self._ap.active(True)

        if password:
            self._ap.config(essid=ssid, password=password, channel=channel,
                            authmode=network.AUTH_WPA2_PSK, hidden=hidden)
        else:
            self._ap.config(essid=ssid, channel=channel,
                            authmode=network.AUTH_OPEN, hidden=hidden)

        self._mode = "ap"
        log.info("AP started. IP: %s", self._ap.ifconfig()[0])
        return True

    def stop(self):
        log.info("Stopping WiFi...")
        if self._sta.isconnected():
            self._sta.disconnect()
        self._sta.active(False)
        self._ap.active(False)
        self._mode = None
        log.info("WiFi stopped")

    def is_connected(self):
        return self._sta.isconnected()

    def get_ip(self):
        if self._mode == "ap":
            return self._ap.ifconfig()[0]
        elif self._mode == "sta" and self._sta.isconnected():
            return self._sta.ifconfig()[0]
        elif self._mode == "mixed":
            return self._sta.ifconfig()[0] if self._sta.isconnected() else self._ap.ifconfig()[0]
        return None

    def get_mac(self):
        return ":".join(["%02x" % b for b in self._sta.config("mac")])

    def get_mode(self):
        return self._mode

    def scan(self):
        """Names of nearby networks, strongest first."""
        was_active = self._sta.active()
        try:
            self._sta.active(True)
            found = sorted(self._sta.scan(), key=lambda net: net[3], reverse=True)
        except OSError as e:
            log.warning("Scan failed: %s", e)
            return []
        finally:
            if not was_active:
                self._sta.active(False)
        names = []
        for entry in found:
            try:
                name = entry[0].decode("utf-8")
            except UnicodeError:
                continue
            if name and name not in names:
                names.append(name)
        return names[:20]

    def rejoin(self, ssid, password):
        """Ask to reconnect without waiting for the result."""
        try:
            self._sta.disconnect()
        except OSError:
            pass
        try:
            self._sta.active(True)
            if password:
                self._sta.connect(ssid, password)
            else:
                self._sta.connect(ssid)
        except OSError as e:
            log.warning("Rejoin failed: %s", e)
