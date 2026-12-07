"""Capture same-moment chessboard images from all configured cameras.

Press Space to save one synchronized sample for every camera; press Esc to quit.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/cameras.yaml"))
    parser.add_argument(
        "--output", type=Path, default=Path("assets/calibration/extrinsics_samples")
    )
    args = parser.parse_args()

    config = yaml.safe_load(args.config.read_text(encoding="utf-8")) or {}
    camera_items = config.get("cameras", [])
    if len(camera_items) < 2:
        parser.error("At least two cameras must be configured in the camera YAML.")

    captures = {}
    try:
        for item in camera_items:
            camera_id = str(item["id"])
            source = item["source"]
            backend_name = str(item.get("backend", "any")).lower()
            backends = {"any": cv2.CAP_ANY, "msmf": cv2.CAP_MSMF, "dshow": cv2.CAP_DSHOW}
            if backend_name not in backends:
                raise ValueError(f"Unsupported backend for {camera_id}: {backend_name}")
            capture = cv2.VideoCapture(source, backends[backend_name])
            if not capture.isOpened():
                raise RuntimeError(f"Could not open camera {camera_id} ({source!r})")
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, int(item.get("width", 1280)))
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, int(item.get("height", 720)))
            captures[camera_id] = capture
            print(f"Opened {camera_id}: source={source!r}, backend={backend_name}")

        sample_index = 0
        print("Show the same chessboard to every camera. Space saves one synchronized set; Esc exits.")
        while True:
            frames = {}
            for camera_id, capture in captures.items():
                if not capture.grab():
                    raise RuntimeError(f"Camera {camera_id} failed to grab a frame")
            for camera_id, capture in captures.items():
                ok, frame = capture.retrieve()
                if not ok or frame is None:
                    raise RuntimeError(f"Camera {camera_id} failed to retrieve a frame")
                frames[camera_id] = frame
                cv2.imshow(f"Calibration - {camera_id}", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == 27:
                break
            if key == 32:
                stem = f"sample_{sample_index:04d}.png"
                for camera_id, frame in frames.items():
                    folder = args.output / camera_id
                    folder.mkdir(parents=True, exist_ok=True)
                    if not cv2.imwrite(str(folder / stem), frame):
                        raise RuntimeError(f"Failed to save {camera_id}/{stem}")
                sample_index += 1
                print(f"Saved synchronized set {stem} for {len(frames)} cameras")
    finally:
        for capture in captures.values():
            capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
