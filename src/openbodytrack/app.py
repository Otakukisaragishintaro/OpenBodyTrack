"""OpenCV multi-camera 2D pose preview."""

import argparse
from pathlib import Path

import cv2
import yaml

from openbodytrack.capture import CameraCapture
from openbodytrack.diagnostics import FpsMeter
from openbodytrack.pose import MediaPipePoseDetector


def load_config(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cameras = data.get("cameras", [])
    if not cameras:
        raise ValueError(f"No cameras configured in {path}")
    ids = [camera.get("id") for camera in cameras]
    if any(not camera_id for camera_id in ids) or len(set(ids)) != len(ids):
        raise ValueError("Every camera must have a unique, non-empty id")
    for camera in cameras:
        if "source" not in camera:
            raise ValueError(f"Camera '{camera['id']}' has no source")
    return cameras


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenBodyTrack 2D camera/pose MVP")
    parser.add_argument("--config", type=Path, default=Path("config/cameras.yaml"))
    args = parser.parse_args()
    cameras_cfg = load_config(args.config)
    captures: list[CameraCapture] = []
    detectors: dict[str, MediaPipePoseDetector] = {}
    meters: dict[str, FpsMeter] = {}
    try:
        for item in cameras_cfg:
            capture = CameraCapture(item["id"], item["source"], int(item.get("width", 1280)),
                                    int(item.get("height", 720)), int(item.get("fps", 30)))
            capture.start()
            captures.append(capture)
            detectors[capture.camera_id] = MediaPipePoseDetector()
            meters[capture.camera_id] = FpsMeter()
            print(f"[camera] {capture.camera_id}: opened {item['source']!r}")

        while True:
            for capture in captures:
                frame = capture.read_latest()
                if frame is None:
                    if capture.error:
                        print(f"[camera] {capture.error}")
                        capture.error = None
                    continue
                detector = detectors[capture.camera_id]
                pose = detector.detect(frame.image)
                view = detector.draw(frame.image, pose)
                fps = meters[capture.camera_id].tick()
                cv2.putText(view, f"{capture.camera_id} | {fps:.1f} FPS", (16, 32),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 220, 40), 2, cv2.LINE_AA)
                cv2.imshow(f"OpenBodyTrack - {capture.camera_id}", view)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
    finally:
        for capture in captures:
            capture.stop()
        for detector in detectors.values():
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
