"""Multi-camera markerless full-body tracking preview.

This is the first end-to-end FBT validation path: synchronized camera frames,
MediaPipe 2D pose inference, calibrated 3D triangulation, and a two-view 3D
skeleton preview. VRChat/SteamVR output is intentionally a separate next stage.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import cv2
import numpy as np
import yaml

from openbodytrack.capture import BACKENDS, CameraCapture
from openbodytrack.diagnostics import FpsMeter
from openbodytrack.multiview import (
    MultiViewTriangulator,
    Pose3D,
    latest_frames_are_synchronized,
    load_camera_rig,
)
from openbodytrack.pose import MediaPipePoseDetector
from openbodytrack.skeleton import Pose2D

logger = logging.getLogger(__name__)

POSE_EDGES = (
    ("left_shoulder", "right_shoulder"),
    ("left_shoulder", "left_elbow"),
    ("left_elbow", "left_wrist"),
    ("right_shoulder", "right_elbow"),
    ("right_elbow", "right_wrist"),
    ("left_shoulder", "left_hip"),
    ("right_shoulder", "right_hip"),
    ("left_hip", "right_hip"),
    ("left_hip", "left_knee"),
    ("left_knee", "left_ankle"),
    ("right_hip", "right_knee"),
    ("right_knee", "right_ankle"),
    ("nose", "left_eye"),
    ("nose", "right_eye"),
    ("left_eye", "left_ear"),
    ("right_eye", "right_ear"),
)


def _draw_3d_preview(pose: Pose3D, width: int = 900, height: int = 520):
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.putText(canvas, "3D BODY RECONSTRUCTION", (24, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.75, (230, 230, 230), 2, cv2.LINE_AA)
    points = pose.by_name()
    if len(points) < 4:
        cv2.putText(canvas, "Waiting for 2+ camera observations...",
                    (24, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (120, 190, 230), 1, cv2.LINE_AA)
        return canvas

    panels = (
        ("FRONT  X-Y", 20, 430, 0),
        ("SIDE  Z-Y", 470, 880, 2),
    )
    for title, left, right, horizontal_axis in panels:
        cv2.putText(canvas, title, (left + 8, 62),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.58, (190, 210, 230), 1, cv2.LINE_AA)
        names = [
            name for name, item in points.items()
            if item.confidence >= 0.05
        ]
        if not names:
            continue
        horizontal = [points[name].position[horizontal_axis] for name in names]
        vertical = [points[name].position[1] for name in names]
        min_x, max_x = min(horizontal), max(horizontal)
        min_y, max_y = min(vertical), max(vertical)
        span_x = max(max_x - min_x, 0.15)
        span_y = max(max_y - min_y, 0.25)
        scale = min((right - left - 50) / span_x, (height - 120) / span_y)
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0

        def to_pixel(
            name: str,
            panel_left=left,
            panel_right=right,
            axis=horizontal_axis,
            x_center=center_x,
            y_center=center_y,
            pixel_scale=scale,
        ):
            item = points.get(name)
            if item is None:
                return None
            x = int((panel_left + panel_right) / 2 + (item.position[axis] - x_center) * pixel_scale)
            y = int(300 + (item.position[1] - y_center) * pixel_scale)
            return x, y

        for start, end in POSE_EDGES:
            a, b = to_pixel(start), to_pixel(end)
            if a is not None and b is not None:
                cv2.line(canvas, a, b, (60, 190, 245), 3, cv2.LINE_AA)
        for name in names:
            pixel = to_pixel(name)
            if pixel is not None:
                cv2.circle(canvas, pixel, 5, (80, 230, 130), -1, cv2.LINE_AA)
    cv2.putText(canvas, f"Reconstructed joints: {len(points)}",
                (24, height - 18), cv2.FONT_HERSHEY_SIMPLEX,
                0.55, (210, 210, 210), 1, cv2.LINE_AA)
    return canvas


def _load_camera_config(path: Path) -> list[dict]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cameras = payload.get("cameras", [])
    if len(cameras) < 2:
        raise ValueError("FBT requires at least two cameras in the camera config")
    ids = [str(item["id"]) for item in cameras]
    if len(set(ids)) != len(ids):
        raise ValueError("Camera IDs must be unique")
    for item in cameras:
        item.setdefault("backend", "any")
        item.setdefault("width", 1280)
        item.setdefault("height", 720)
        item.setdefault("fps", 30)
        if item["backend"] not in BACKENDS:
            raise ValueError(f"Unsupported camera backend: {item['backend']}")
    return cameras


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/cameras.yaml"))
    parser.add_argument(
        "--calibration", type=Path, default=Path("assets/calibration/multiview.yaml")
    )
    parser.add_argument("--model-complexity", type=int, choices=(0, 1, 2), default=1)
    parser.add_argument("--minimum-visibility", type=float, default=0.35)
    parser.add_argument("--maximum-skew-ms", type=float, default=40.0)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING"), default="INFO")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    camera_items = _load_camera_config(args.config)
    cameras = load_camera_rig(str(args.calibration))
    configured_ids = {str(item["id"]) for item in camera_items}
    if configured_ids != set(cameras):
        raise ValueError(
            "Camera config IDs must exactly match calibration IDs. "
            f"config={sorted(configured_ids)}, calibration={sorted(cameras)}"
        )
    for item in camera_items:
        model = cameras[str(item["id"])]
        if (int(item["width"]), int(item["height"])) != (
            model.image_width, model.image_height
        ):
            raise ValueError(
                f"{item['id']} capture size does not match calibration "
                f"({model.image_width}x{model.image_height})"
            )

    captures: dict[str, CameraCapture] = {}
    detectors: dict[str, MediaPipePoseDetector] = {}
    triangulator = MultiViewTriangulator(
        cameras,
        minimum_confidence=args.minimum_visibility,
        maximum_timestamp_skew_seconds=args.maximum_skew_ms / 1000.0,
    )
    fps_meter = FpsMeter()
    max_skew_seconds = args.maximum_skew_ms / 1000.0
    try:
        for item in camera_items:
            camera_id = str(item["id"])
            capture = CameraCapture(
                camera_id, item["source"], int(item["width"]), int(item["height"]),
                int(item["fps"]), str(item["backend"]),
            )
            capture.start()
            captures[camera_id] = capture
            detectors[camera_id] = MediaPipePoseDetector(
                model_complexity=args.model_complexity,
                min_detection_confidence=args.minimum_visibility,
                min_tracking_confidence=args.minimum_visibility,
            )
            logger.info("FBT camera ready id=%s", camera_id)

        print("多摄像头全身追踪已启动。按 Q 或 Esc 退出。")
        print("当前阶段：2D Pose -> 标定坐标系三角化 -> 3D 骨架预览；尚未输出 VR Tracker。")
        while True:
            packets = {
                camera_id: capture.read_latest()
                for camera_id, capture in captures.items()
            }
            available = {
                camera_id: packet for camera_id, packet in packets.items()
                if packet is not None
            }
            pose_inputs = {}
            if len(available) >= 2 and latest_frames_are_synchronized(
                {key: packet.timestamp for key, packet in available.items()},
                max_skew_seconds,
            ):
                for camera_id, packet in available.items():
                    frame = packet.image.copy()
                    pose = detectors[camera_id].detect(frame)
                    if pose is not None:
                        pose_inputs[camera_id] = Pose2D(
                            timestamp=packet.timestamp, landmarks=pose.landmarks
                        )
                        detectors[camera_id].draw(frame, pose)
                    cv2.imshow(f"OpenBodyTrack - {camera_id}", frame)

            reconstructed = triangulator.triangulate_poses(pose_inputs)
            fps = fps_meter.tick()
            preview = _draw_3d_preview(reconstructed)
            cv2.putText(
                preview,
                f"{fps:.1f} FPS | views={len(pose_inputs)} | skew<={args.maximum_skew_ms:.0f}ms",
                (24, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (90, 220, 130), 1, cv2.LINE_AA,
            )
            cv2.imshow("OpenBodyTrack - 3D FBT", preview)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
    except Exception:
        logger.exception("FBT pipeline failed")
        raise
    finally:
        for capture in captures.values():
            capture.stop()
        for detector in detectors.values():
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
