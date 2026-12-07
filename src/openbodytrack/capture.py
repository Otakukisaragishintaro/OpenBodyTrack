"""Threaded camera capture. Keeps only the newest frame to limit latency."""

from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import perf_counter

import cv2


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    image: object
    timestamp: float


class CameraCapture:
    def __init__(self, camera_id: str, source: int | str, width: int, height: int, fps: int) -> None:
        self.camera_id = camera_id
        self.source = source
        self.width = width
        self.height = height
        self.fps = fps
        self._capture: cv2.VideoCapture | None = None
        self._thread: Thread | None = None
        self._stop = Event()
        self._lock = Lock()
        self._latest: CapturedFrame | None = None
        self.error: str | None = None

    def start(self) -> None:
        self._capture = cv2.VideoCapture(self.source)
        if not self._capture.isOpened():
            self._capture.release()
            self._capture = None
            raise RuntimeError(f"Camera '{self.camera_id}' could not open source {self.source!r}")
        self._capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._capture.set(cv2.CAP_PROP_FPS, self.fps)
        self._stop.clear()
        self._thread = Thread(target=self._reader, name=f"capture-{self.camera_id}", daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        assert self._capture is not None
        while not self._stop.is_set():
            ok, image = self._capture.read()
            if not ok:
                self.error = f"Camera '{self.camera_id}' stopped returning frames"
                self._stop.wait(0.05)
                continue
            frame = CapturedFrame(image=image, timestamp=perf_counter())
            with self._lock:
                self._latest = frame

    def read_latest(self) -> CapturedFrame | None:
        with self._lock:
            frame = self._latest
            self._latest = None
            return frame

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._capture is not None:
            self._capture.release()
            self._capture = None
