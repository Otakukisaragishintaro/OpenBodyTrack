"""Camera enumeration and live-feed diagnostics for Windows."""

import argparse
import logging

import cv2
import numpy as np

from openbodytrack.capture import BACKENDS
from openbodytrack.logging_utils import configure_logging

logger = logging.getLogger(__name__)


def inspect_camera(index: int, backend: str, width: int, height: int,
                   sample_frames: int = 20) -> dict:
    capture = cv2.VideoCapture(index, BACKENDS[backend])
    result = {"index": index, "backend": backend, "opened": capture.isOpened()}
    if not capture.isOpened():
        capture.release()
        logger.warning("camera unavailable index=%d backend=%s", index, backend)
        return result
    result["backend_name"] = capture.getBackendName()
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    frames = []
    for _ in range(sample_frames):
        ok, frame = capture.read()
        if ok and frame is not None:
            frames.append(frame)
    result["frames_received"] = len(frames)
    if frames:
        frame = frames[-1]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        result.update(width=int(frame.shape[1]), height=int(frame.shape[0]),
                      mean_luma=round(float(np.mean(gray)), 2),
                      std_luma=round(float(np.std(gray)), 2),
                      channels=int(1 if frame.ndim == 2 else frame.shape[2]))
        logger.info("camera sample index=%d backend=%s size=%sx%s frames=%d "
                    "mean_luma=%.2f std_luma=%.2f",
                    index, backend, result["width"], result["height"],
                    len(frames), result["mean_luma"], result["std_luma"])
    capture.release()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Enumerate and test OpenCV camera devices")
    parser.add_argument("--max-index", type=int, default=8)
    parser.add_argument("--backend", choices=sorted(BACKENDS), default="any")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        default="INFO")
    parser.add_argument("--log-file", action="store_true")
    args = parser.parse_args()
    configure_logging(args.log_level, args.log_file)
    found = 0
    for index in range(args.max_index):
        result = inspect_camera(index, args.backend, args.width, args.height)
        if result["opened"]:
            found += 1
            print(result)
    print(f"Camera scan complete: {found} device(s) opened using {args.backend}.")
    print("OpenCV indices do not reliably identify RGB versus IR sensors.")


if __name__ == "__main__":
    main()
