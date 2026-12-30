"""
Motion and brightness from ordinary JPEG frames, so detection can run while
the live view is in use. Frames are decoded small with the `jpeg` module that
ships in the camera firmware. Without it, the change in JPEG size is used and
ignored zones have no effect.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import jpeg as _jpeg
except ImportError:
    _jpeg = None

from .log import get_logger

log = get_logger("vision")

COLS, ROWS = 8, 6           # zone grid shown on the Motion page
_PIXEL_DELTA = 24
_SIZES = {"QQVGA": (160, 120), "QCIF": (176, 144), "HQVGA": (240, 176),
          "QVGA": (320, 240), "CIF": (400, 296), "HVGA": (480, 320),
          "VGA": (640, 480), "SVGA": (800, 600), "XGA": (1024, 768),
          "HD": (1280, 720), "SXGA": (1280, 1024), "UXGA": (1600, 1200),
          "FHD": (1920, 1080), "QXGA": (2048, 1536)}


def decode_size(frame_size):
    """A small decode size: multiple of 8, at least 1/8 of the original."""
    width, height = _SIZES.get(frame_size, (800, 600))
    w = min(width, max(160, (width + 63) // 64 * 8))
    w -= w % 8
    h = (w * height // width + 7) // 8 * 8
    return w, min(h, height - height % 8)


def samples_from_rgb565(raw, width, height, step=4):
    """Green channel of every step-th pixel of big-endian RGB565."""
    out = bytearray()
    for y in range(0, height, step):
        for i in range(y * width * 2, (y + 1) * width * 2, step * 2):
            out.append(((raw[i] & 7) << 5) | ((raw[i + 1] >> 5) << 2))
    return out


def changed_percent(before, after, cols, ignore=""):
    """
    Percentage of samples (outside ignored zones) that changed, after removing
    an overall brightness shift. `cols` is the number of samples per row.
    """
    count = min(len(before), len(after))
    if not count:
        return 0.0
    rows = count // cols
    watched = range(count)
    if ignore:
        watched = [i for i in watched if ignore[
            (i // cols) * ROWS // rows * COLS + (i % cols) * COLS // cols] != "1"]
    if not watched:
        return 0.0
    # Ignored zones must not influence the brightness correction either.
    shift = sum([after[i] - before[i] for i in watched]) // len(watched)
    changed = 0
    for i in watched:
        if abs(after[i] - before[i] - shift) > _PIXEL_DELTA:
            changed += 1
    return changed * 100 / len(watched)


class Detector:
    def __init__(self, frame_size):
        self.width, self.height = decode_size(frame_size)
        self.cols = (self.width + 3) // 4
        self.brightness = None
        self.precise = False
        self._decoder = None
        self._previous = None
        if _jpeg:
            try:
                self._decoder = _jpeg.Decoder(
                    pixel_format="RGB565_BE", scale_width=self.width,
                    scale_height=self.height)
                self.precise = True
            except Exception as e:
                log.warning("JPEG decoder unavailable: %s", e)

    def reset(self):
        self._previous = None

    def update(self, frame, ignore=""):
        """Score `frame` against the last one. 0 for the first frame."""
        current = None
        if self._decoder:
            try:
                raw = self._decoder.decode(frame)
                current = samples_from_rgb565(raw, self.width, self.height)
                self.brightness = sum(current) // len(current)
            except Exception as e:
                log.warning("Decode failed, using frame size: %s", e)
                self._decoder = None
                self.precise = False
                self._previous = None
        if current is None:
            current = len(frame)
        previous, self._previous = self._previous, current
        if previous is None or type(previous) != type(current):
            return 0.0
        if isinstance(current, int):
            return abs(current - previous) * 100 / max(1, previous)
        return changed_percent(previous, current, self.cols, ignore)
