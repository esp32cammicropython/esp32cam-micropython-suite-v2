"""
SD Card Manager for ESP32-CAM.

Uses a module-level singleton so the card is initialized exactly once no
matter how many apps/components call it (the v2 "Singleton" idea, kept and
made configurable).

Notes:
- Mount parameters are configurable via config.json (sd.slot, sd.sck,
  sd.mosi, sd.miso, sd.cs, sd.freq). The default (slot=1, no pin overrides)
  is the plain SDMMC slot-1 wiring of the AI-Thinker. In 1-bit mode the
  card leaves GPIO 4, 12 and 13 free for peripherals.
- The gallery directory is honoured for saves AND listings (previously the
  directory argument was silently ignored and hard-coded to /sd/captures).
- A failed mount is reported; there is no 4-bit fallback.
"""

import os
import time
import gc
from .compat import ticks_ms, ticks_diff
from .log import get_logger

log = get_logger("sd")

# Module-level singleton state
_is_mounted = False
_failed_at = None
_sd_instance = None
_mount_cfg = None


def _path_exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_capture(name):
    name = name.lower()  # no tuple form: older MicroPython lacks it
    return name.endswith(".jpg") or name.endswith(".jpeg") or name.endswith(".mjpeg")


def capture_time(name):
    """Sort key: the timestamp part of "prefix_YYYYmmdd-HHMMSS.ext"."""
    parts = name.split("_", 1)
    return parts[1] if len(parts) == 2 else name


def _build_sdcard():
    """Create the machine.SDCard instance from the given mount config."""
    import machine
    kwargs = {}
    for key in ("sck", "mosi", "miso", "cs"):
        if _mount_cfg.get(key) is not None:
            kwargs[key] = int(_mount_cfg[key])
    if kwargs:
        # SPI-mode style with explicit pins
        kwargs["slot"] = int(_mount_cfg.get("slot", 2))
        if _mount_cfg.get("freq"):
            kwargs["freq"] = int(_mount_cfg["freq"])
        return machine.SDCard(**kwargs)
    # Plain SDMMC slot (AI-Thinker default: slot 1)
    return machine.SDCard(slot=int(_mount_cfg.get("slot", 1)),
                          width=1,
                          freq=int(_mount_cfg.get("freq") or 20000000))


def _ensure_mounted(mount_cfg):
    """
    Internal: guarantee the SD card is mounted safely.

    The first successful configuration wins; later calls with different
    settings reuse the existing mount and log a warning.
    """
    global _is_mounted, _sd_instance, _mount_cfg

    if _is_mounted:
        # Double-check that the OS still sees the mount point
        try:
            os.listdir(mount_cfg["mount_point"])
            return True
        except OSError:
            # It was unmounted or the card is gone; reset state and retry
            _is_mounted = False
            _sd_instance = None

    global _failed_at
    if _failed_at is not None and ticks_diff(ticks_ms(), _failed_at) < 30000:
        return False

    if _mount_cfg is not None and _mount_cfg != mount_cfg:
        log.warning("SD already configured with different settings; "
                    "reusing the first configuration")

    mount_point = mount_cfg["mount_point"]
    gallery_dir = mount_cfg["gallery_dir"]

    log.info("Mounting SD card...")
    gc.collect()

    try:
        _mount_cfg = dict(mount_cfg)
        _sd_instance = _build_sdcard()
        os.mount(_sd_instance, mount_point)
        _failed_at = None
        log.info("SD card mounted at %s", mount_point)
    except Exception as e:
        # No fall back to the firmware default: 4-bit mode would drive the
        # flash LED pin.
        log.error("Failed to mount SD card: %s", e)
        _failed_at = ticks_ms()
        _sd_instance = None
        return False

    _is_mounted = True

    # Ensure gallery directory exists
    try:
        if gallery_dir != mount_point and not _path_exists(gallery_dir):
            os.mkdir(gallery_dir)
        log.info("Gallery directory ready at %s", gallery_dir)
    except OSError as e:
        log.warning("Could not create gallery directory %s: %s", gallery_dir, e)

    return True


class SDManager:
    """Public API wrapper around the singleton mount."""

    def __init__(self, cfg=None, mount_point="/sd", gallery_dir="/sd/captures"):
        if cfg is not None:
            mount_point = cfg.get("sd.mount_point", "/sd")
            gallery_dir = cfg.get("sd.gallery_dir", "/sd/captures")
        self.mount_point = mount_point
        self.gallery_dir = gallery_dir
        self._config = cfg

    def _mount_cfg(self):
        cfg = self._config
        def get(key, default=None):
            return cfg.get("sd." + key, default) if cfg is not None else default
        return {
            "mount_point": self.mount_point,
            "gallery_dir": self.gallery_dir,
            "slot": get("slot", 1),
            "sck": get("sck"),
            "mosi": get("mosi"),
            "miso": get("miso"),
            "cs": get("cs"),
            "freq": get("freq", 20000000),
        }

    def mount(self):
        return _ensure_mounted(self._mount_cfg())

    def is_mounted(self):
        return _is_mounted

    def unmount(self):
        global _is_mounted, _sd_instance
        if not _is_mounted:
            return
        try:
            os.umount(self.mount_point)
            _is_mounted = False
            _sd_instance = None
            log.info("SD card unmounted")
        except Exception as e:
            log.error("Failed to unmount SD card: %s", e)

    def list_images(self, limit=None, offset=0):
        """Saved photos and recordings, newest first."""
        if not _ensure_mounted(self._mount_cfg()):
            return []
        try:
            files = [f for f in os.listdir(self.gallery_dir) if is_capture(f)]
        except OSError as e:
            log.error("Failed to list gallery files: %s", e)
            return []
        files.sort(key=capture_time, reverse=True)
        return files[offset:None if limit is None else offset + limit]

    def new_path(self, prefix, suffix):
        """An unused timestamped file name in the gallery."""
        t = time.localtime()
        stem = "%s_%04d%02d%02d-%02d%02d%02d" % (prefix, t[0], t[1], t[2],
                                                t[3], t[4], t[5])
        name, n = stem + suffix, 1
        while _path_exists(self.gallery_dir + "/" + name):
            n += 1
            name = "%s-%d%s" % (stem, n, suffix)
        return name, self.gallery_dir + "/" + name

    def make_room(self):
        """Delete the oldest captures when sd.auto_delete is on."""
        cfg = self._config
        if cfg is None or not cfg.get("sd.auto_delete", False):
            return
        wanted = cfg.get("sd.min_free_mb", 50) * 1024 * 1024
        # Some builds report a nonsense card size; never delete on that basis.
        if self.get_total_space() < 100 * 1024 * 1024:
            return
        for name in reversed(self.list_images()):
            if self.get_free_space() >= wanted:
                break
            try:
                os.remove(self.get_image_path(name))
                log.info("Deleted old capture %s", name)
            except OSError:
                break

    def save_image(self, jpeg_data, prefix="capture"):
        if not _ensure_mounted(self._mount_cfg()):
            return None
        filepath = None
        try:
            self.make_room()
            filename, filepath = self.new_path(prefix, ".jpg")
            with open(filepath, "wb") as f:
                f.write(jpeg_data)
            log.info("Saved %s (%d bytes)", filename, len(jpeg_data))
            return filename
        except OSError as e:
            log.error("Failed to save image to SD: %s", e)
            try:
                os.remove(filepath)  # no half-written photos
            except (OSError, TypeError):
                pass
            return None

    def get_image_path(self, filename):
        return self.gallery_dir + "/" + filename

    def get_free_space(self):
        if not _is_mounted:
            return 0
        try:
            stat = os.statvfs(self.mount_point)
            return stat[0] * stat[3]
        except Exception:
            return 0

    def get_total_space(self):
        if not _is_mounted:
            return 0
        try:
            stat = os.statvfs(self.mount_point)
            return stat[0] * stat[2]
        except Exception:
            return 0
