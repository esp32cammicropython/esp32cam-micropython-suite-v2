"""One place that turns the wifi.* settings into a working network."""
from .log import get_logger

log = get_logger("netsetup")


def connect_station(cfg, wifi, preserve_ap=False, timeout=15):
    """Join the configured network. False when there is none or it fails."""
    ssid = cfg.get("wifi.sta.ssid")
    if not ssid:
        return False
    return wifi.start_sta(
        ssid, cfg.get("wifi.sta.password", ""),
        hostname=cfg.get("wifi.sta.hostname", "esp32cam"), timeout=timeout,
        reconnect=cfg.get("wifi.sta.reconnect", True),
        sync_ntp=cfg.get("ntp.enabled", True),
        ntp_offset=cfg.get("ntp.timezone_offset", 0),
        preserve_ap=preserve_ap)


def start_access_point(cfg, wifi):
    wifi.start_ap(cfg.get("wifi.ap.ssid", "ESP32CAM-Setup"),
                  cfg.get("wifi.ap.password", ""),
                  channel=cfg.get("wifi.ap.channel", 1))


def connect(cfg, wifi, force_ap=False):
    """
    Bring the network up for the web app. Never changes the saved settings.

    Returns (ap_ip or None, fallback). `fallback` is True when the access
    point is only there because joining the configured network failed.
    """
    mode = "ap" if force_ap else cfg.get("wifi.mode", "sta")
    has_ssid = bool(cfg.get("wifi.sta.ssid"))
    if mode == "sta" and has_ssid and connect_station(cfg, wifi):
        return None, False
    start_access_point(cfg, wifi)
    ap_ip = wifi.get_ip()
    if mode == "mixed":
        connect_station(cfg, wifi, preserve_ap=True)
    return ap_ip, mode == "sta" and has_ssid
