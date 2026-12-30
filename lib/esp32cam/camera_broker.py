"""Shared async camera access for stream, snapshot and recording consumers.

The broker deliberately does not retain JPEG frames: on ESP32-CAM, keeping a
second large frame in Python heap can cause avoidable memory pressure. Every
consumer gets an independent immutable bytes object from the camera wrapper,
while the physical driver capture is serialized by one lock.
"""
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio


class CameraBroker:
    """Serialize concurrent capture requests and expose basic diagnostics."""
    def __init__(self, camera):
        if camera is None:
            raise ValueError("camera is required")
        self.camera = camera
        self._lock = asyncio.Lock()
        self.capture_count = 0
        self.failure_count = 0
        self.busy_waiters = 0
        self.last_frame_bytes = 0
        self.last_error = None

    async def capture(self, fresh=False):
        """
        Return one JPEG frame, or None when the driver reports failure.
        `fresh` discards a possibly old buffered frame first (snapshots).
        """
        # Lock acquisition is the single serialization point for all users.
        if getattr(self._lock, "locked", None) and self._lock.locked():
            self.busy_waiters += 1
        async with self._lock:
            try:
                if fresh:
                    await self.camera.capture()
                frame = await self.camera.capture()
                if frame:
                    self.capture_count += 1
                    self.last_frame_bytes = len(frame)
                    self.last_error = None
                else:
                    self.failure_count += 1
                    self.last_error = "camera returned no frame"
                return frame
            except Exception as exc:
                self.failure_count += 1
                self.last_error = str(exc)
                raise

    def get_status(self):
        return {
            "captures": self.capture_count,
            "failures": self.failure_count,
            "wait_count": self.busy_waiters,
            "last_frame_bytes": self.last_frame_bytes,
            "last_error": self.last_error,
        }
