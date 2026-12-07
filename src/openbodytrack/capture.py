"""Threaded camera capture with selectable Windows capture backends."""

import logging
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import perf_counter

import cv2

logger = logging.getLogger(__name__)
BACKENDS = {"any": cv2.CAP_ANY, "msmf": cv2.CAP_MSMF, "dshow": cv2.CAP_DSHOW}


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    image: object
    timestamp: float


class CameraCapture:
    def __init__(self, camera_id: str, source: int | str, width: int, height: int,
                 fps: int, backend: str = "any") -> None:
        self.camera_id, self.source = camera_id, source
        self.width, self.height, self.fps = width, height, fps
        self.backend = backend.lower()
        if self.backend not in BACKENDS:
            raise ValueError(f"Unsupported backend {backend!r}; choose {', '.join(BACKENDS)}")
        self._capture = None
        self._thread = None
        self._stop, self._lock = Event(), Lock()
        self._latest = None
        self.error = None
        self.frames_read = 0

    def start(self) -> None:
        logger.info("opening camera id=%s source=%r backend=%s",
                    self.camera_id, self.source, self.backend)
        self._capture = cv2.VideoCapture(self.source, BACKENDS[self.backend])
        if not self._capture.isOpened():
            self._capture.release()
            self._capture = None
            logger.error("camera open failed id=%s source=%r backend=%s",
                         self.camera_id, self.source, self.backend)
            raise RuntimeError(f"Camera '{self.camera_id}' could not open {self.source!r} "
                               f"with backend {self.backend}")
        self._capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._capture.set(cv2.CAP_PROP_FPS, self.fps)
        logger.info("camera opened id=%s backend_name=%s requested=%sx%s@%s",
                    self.camera_id, self._capture.getBackendName(),
                    self.width, self.height, self.fps)
        self._stop.clear()
        self._thread = Thread(target=self._reader, name=f"capture-{self.camera_id}", daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        assert self._capture is not None
        while not self._stop.is_set():
            ok, image = self._capture.read()
            if not ok:
                self.error = f"Camera '{self.camera_id}' stopped returning frames"
                logger.warning("camera frame read failed id=%s total_frames=%s",
                               self.camera_id, self.frames_read)
                self._stop.wait(0.1)
                continue
            self.frames_read += 1
            with self._lock:
                self._latest = CapturedFrame(image=image, timestamp=perf_counter())

    def read_latest(self):
        with self._lock:
            frame, self._latest = self._latest, None
            return frame

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        logger.info("camera stopped id=%s frames_read=%s", self.camera_id, self.frames_read)
