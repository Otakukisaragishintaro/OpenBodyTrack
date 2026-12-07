"""OpenCV multi-camera 2D pose preview with detailed diagnostics."""

import argparse
import logging
from pathlib import Path

import cv2
import yaml

from openbodytrack.capture import BACKENDS, CameraCapture
from openbodytrack.diagnostics import FpsMeter
from openbodytrack.logging_utils import configure_logging
from openbodytrack.pose import MediaPipePoseDetector

logger = logging.getLogger(__name__)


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
        camera.setdefault("backend", "any")
    return cameras


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenBodyTrack 2D camera/pose MVP")
    parser.add_argument("--config", type=Path, default=Path("config/cameras.yaml"))
    parser.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        default="INFO")
    parser.add_argument("--log-file", action="store_true",
                        help="Enable detailed rotating logs in logs/openbodytrack.log")
    args = parser.parse_args()
    configure_logging(args.log_level, args.log_file)
    cameras_cfg = load_config(args.config)
    captures, detectors, meters = [], {}, {}
    try:
        for item in cameras_cfg:
            capture = CameraCapture(
                item["id"], item["source"], int(item.get("width", 1280)),
                int(item.get("height", 720)), int(item.get("fps", 30)),
                item.get("backend", "any"),
            )
            capture.start()
            captures.append(capture)
            detectors[capture.camera_id] = MediaPipePoseDetector()
            meters[capture.camera_id] = FpsMeter()
            logger.info("camera ready id=%s", capture.camera_id)

        while True:
            for capture in captures:
                frame = capture.read_latest()
                if frame is None:
                    if capture.error:
                        logger.warning("%s", capture.error)
                        capture.error = None
                    continue
                detector = detectors[capture.camera_id]
                try:
                    pose = detector.detect(frame.image)
                    view = detector.draw(frame.image, pose)
                    fps = meters[capture.camera_id].tick()
                    logger.debug("frame processed camera=%s pose_detected=%s fps=%.2f",
                                 capture.camera_id, pose is not None, fps)
                    cv2.putText(view, f"{capture.camera_id} | {fps:.1f} FPS", (16, 32),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 220, 40), 2, cv2.LINE_AA)
                    cv2.imshow(f"OpenBodyTrack - {capture.camera_id}", view)
                except Exception:
                    logger.exception("frame processing failed camera=%s", capture.camera_id)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
    except Exception:
        logger.exception("application startup/runtime failure")
        raise
    finally:
        for capture in captures:
            capture.stop()
        for detector in detectors.values():
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
