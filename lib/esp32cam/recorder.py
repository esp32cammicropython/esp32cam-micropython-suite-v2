"""
Background MJPEG recording: JPEG frames written back to back into one file.
The frame rate is part of the file name so the web player can replay it.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from .compat import ticks_ms, ticks_diff
from .log import get_logger

log = get_logger("recorder")

_MIN_FREE = 4 * 1024 * 1024


class VideoRecorder:
    def __init__(self, broker, sd):
        self.broker = broker
        self.sd = sd
        self.is_recording = False
        self.filename = None
        self.fps = 5
        self._task = None

    async def start(self, fps=5, duration=300):
        if self.is_recording:
            return {"status": "error", "message": "Already recording"}
        if not self.sd.mount():
            return {"status": "error", "message": "Insert an SD card to record"}
        self.fps = max(1, min(10, fps))
        duration = max(5, min(3600, duration))
        self.sd.make_room()
        self.filename, path = self.sd.new_path("video", "_%dfps.mjpeg" % self.fps)
        try:
            handle = open(path, "wb")
        except OSError as e:
            return {"status": "error", "message": "Cannot write to SD: %s" % e}
        self.is_recording = True
        self._task = asyncio.create_task(self._record(handle, duration))
        return {"status": "ok", "file": self.filename}

    async def stop(self):
        if not self.is_recording:
            return {"status": "error", "message": "Not recording"}
        self.is_recording = False
        await self._task
        return {"status": "ok", "file": self.filename}

    def get_status(self):
        return {"is_recording": self.is_recording,
                "filename": self.filename, "fps": self.fps}

    async def _record(self, handle, duration):
        interval = 1000 // self.fps
        started = ticks_ms()
        frames = 0
        try:
            while self.is_recording and ticks_diff(ticks_ms(), started) < duration * 1000:
                began = ticks_ms()
                jpeg = await self.broker.capture()
                if jpeg:
                    handle.write(jpeg)
                    frames += 1
                    if frames % 25 == 0:
                        handle.flush()  # limits what a power cut can lose
                        free = self.sd.get_free_space()
                        if 0 < free < _MIN_FREE:
                            log.warning("SD card full; stopping")
                            break
                left = interval - ticks_diff(ticks_ms(), began)
                await asyncio.sleep(max(20, left) / 1000)
        except Exception as e:
            log.error("Recording error: %s", e)
        finally:
            handle.close()
            self.is_recording = False
            log.info("Recorded %d frames to %s", frames, self.filename)


def iter_frames(handle, chunk_size=2048):
    """Yield each JPEG in an .mjpeg file without loading the whole file."""
    buf = b""
    searched = 0
    while True:
        end = buf.find(b"\xff\xd9", searched)
        if end >= 0:
            yield buf[:end + 2]
            buf = buf[end + 2:]
            searched = 0
            continue
        searched = max(0, len(buf) - 1)
        chunk = handle.read(chunk_size)
        if not chunk or len(buf) > 1024 * 1024:  # end, or a damaged file
            return
        buf += chunk
