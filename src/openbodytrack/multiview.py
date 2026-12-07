"""Calibrated multi-view triangulation for markerless full-body tracking.

All camera extrinsics map points from the shared world frame into each camera.
The world unit is inherited from the calibration chessboard square size; it is
not silently assumed to be meters.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import exp, isfinite
from statistics import median

import cv2
import numpy as np
import yaml

from openbodytrack.skeleton import Pose2D


@dataclass(frozen=True, slots=True)
class CameraModel:
    camera_id: str
    image_width: int
    image_height: int
    camera_matrix: np.ndarray
    distortion_coefficients: np.ndarray
    rotation_world_to_camera: np.ndarray
    translation_world_to_camera: np.ndarray

    def __post_init__(self) -> None:
        if not self.camera_id:
            raise ValueError("camera_id must not be empty")
        if self.image_width <= 0 or self.image_height <= 0:
            raise ValueError("camera image dimensions must be positive")
        matrix = np.asarray(self.camera_matrix, dtype=np.float64)
        distortion = np.asarray(self.distortion_coefficients, dtype=np.float64).reshape(-1, 1)
        rotation = np.asarray(self.rotation_world_to_camera, dtype=np.float64)
        translation = np.asarray(self.translation_world_to_camera, dtype=np.float64).reshape(3, 1)
        if matrix.shape != (3, 3):
            raise ValueError("camera_matrix must have shape (3, 3)")
        if rotation.shape != (3, 3):
            raise ValueError("rotation_world_to_camera must have shape (3, 3)")
        if not all(np.isfinite(value).all() for value in (matrix, distortion, rotation, translation)):
            raise ValueError("camera calibration values must be finite")
        if abs(float(np.linalg.det(rotation)) - 1.0) > 1e-2:
            raise ValueError("rotation_world_to_camera must be a proper rotation matrix")
        object.__setattr__(self, "camera_matrix", matrix)
        object.__setattr__(self, "distortion_coefficients", distortion)
        object.__setattr__(self, "rotation_world_to_camera", rotation)
        object.__setattr__(self, "translation_world_to_camera", translation)

    @property
    def projection_matrix(self) -> np.ndarray:
        extrinsic = np.column_stack(
            (self.rotation_world_to_camera, self.translation_world_to_camera)
        )
        return self.camera_matrix @ extrinsic

    def project(self, point_world: np.ndarray) -> tuple[float, float] | None:
        rvec, _ = cv2.Rodrigues(self.rotation_world_to_camera)
        projected, _ = cv2.projectPoints(
            np.asarray(point_world, dtype=np.float64).reshape(1, 1, 3),
            rvec,
            self.translation_world_to_camera,
            self.camera_matrix,
            self.distortion_coefficients,
        )
        camera_point = (
            self.rotation_world_to_camera @ np.asarray(point_world).reshape(3, 1)
            + self.translation_world_to_camera
        )
        if float(camera_point[2, 0]) <= 1e-8:
            return None
        return float(projected[0, 0, 0]), float(projected[0, 0, 1])

    def undistort_pixel(self, x_px: float, y_px: float) -> tuple[float, float]:
        points = np.asarray([[[x_px, y_px]]], dtype=np.float64)
        normalized = cv2.undistortPoints(
            points, self.camera_matrix, self.distortion_coefficients
        )
        return float(normalized[0, 0, 0]), float(normalized[0, 0, 1])


def load_camera_rig(path: str) -> dict[str, CameraModel]:
    """Load the calibrated rig YAML produced by tools/calibrate_extrinsics.py."""
    from pathlib import Path

    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    cameras = {}
    for item in payload.get("cameras", []):
        camera = CameraModel(
            camera_id=str(item["id"]),
            image_width=int(item["image_width"]),
            image_height=int(item["image_height"]),
            camera_matrix=np.asarray(item["camera_matrix"], dtype=np.float64),
            distortion_coefficients=np.asarray(
                item["distortion_coefficients"], dtype=np.float64
            ),
            rotation_world_to_camera=np.asarray(
                item["rotation_world_to_camera"], dtype=np.float64
            ),
            translation_world_to_camera=np.asarray(
                item["translation_world_to_camera"], dtype=np.float64
            ),
        )
        if camera.camera_id in cameras:
            raise ValueError(f"Duplicate camera ID in calibration: {camera.camera_id}")
        cameras[camera.camera_id] = camera
    if len(cameras) < 2:
        raise ValueError(f"Calibration file {path} must contain at least two cameras")
    return cameras


@dataclass(frozen=True, slots=True)
class LandmarkObservation:
    camera_id: str
    x_px: float
    y_px: float
    confidence: float
    timestamp: float

    def __post_init__(self) -> None:
        values = (self.x_px, self.y_px, self.confidence, self.timestamp)
        if not all(isfinite(value) for value in values):
            raise ValueError("landmark observation values must be finite")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class Landmark3D:
    name: str
    position: tuple[float, float, float]
    confidence: float
    reprojection_error_px: float
    camera_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Pose3D:
    timestamp: float
    landmarks: tuple[Landmark3D, ...]
    coordinate_space: str = "calibrated_camera_world"

    def by_name(self) -> dict[str, Landmark3D]:
        return {landmark.name: landmark for landmark in self.landmarks}


class MultiViewTriangulator:
    """Confidence-weighted DLT triangulation with reprojection outlier rejection."""

    def __init__(
        self,
        cameras: Mapping[str, CameraModel],
        minimum_confidence: float = 0.35,
        maximum_timestamp_skew_seconds: float = 0.05,
        maximum_reprojection_error_px: float = 8.0,
    ) -> None:
        if len(cameras) < 2:
            raise ValueError("at least two calibrated cameras are required")
        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1")
        if maximum_timestamp_skew_seconds < 0:
            raise ValueError("maximum_timestamp_skew_seconds must not be negative")
        if maximum_reprojection_error_px <= 0:
            raise ValueError("maximum_reprojection_error_px must be positive")
        self.cameras = dict(cameras)
        self.minimum_confidence = minimum_confidence
        self.maximum_timestamp_skew_seconds = maximum_timestamp_skew_seconds
        self.maximum_reprojection_error_px = maximum_reprojection_error_px

    def triangulate_landmark(
        self, name: str, observations: Sequence[LandmarkObservation]
    ) -> Landmark3D | None:
        usable = [
            observation for observation in observations
            if observation.camera_id in self.cameras
            and observation.confidence >= self.minimum_confidence
        ]
        if len({item.camera_id for item in usable}) < 2:
            return None
        timestamps = [item.timestamp for item in usable]
        if max(timestamps) - min(timestamps) > self.maximum_timestamp_skew_seconds:
            return None

        # Reject the worst reprojection outlier while retaining at least two views.
        active = list(usable)
        while len(active) >= 2:
            point = self._solve_dlt(active)
            if point is None:
                return None
            errors = []
            for observation in active:
                projected = self.cameras[observation.camera_id].project(point)
                if projected is None:
                    return None
                error = float(np.hypot(
                    projected[0] - observation.x_px,
                    projected[1] - observation.y_px,
                ))
                errors.append((error, observation))
            worst_error, worst_observation = max(errors, key=lambda item: item[0])
            if worst_error <= self.maximum_reprojection_error_px:
                mean_error = float(np.mean([error for error, _ in errors]))
                mean_confidence = float(np.mean([item.confidence for item in active]))
                confidence = mean_confidence * exp(
                    -mean_error / self.maximum_reprojection_error_px
                )
                return Landmark3D(
                    name=name,
                    position=tuple(float(value) for value in point),
                    confidence=max(0.0, min(1.0, confidence)),
                    reprojection_error_px=mean_error,
                    camera_ids=tuple(item.camera_id for item in active),
                )
            if len(active) == 2:
                return None
            active.remove(worst_observation)
        return None

    def _solve_dlt(self, observations: Sequence[LandmarkObservation]) -> np.ndarray | None:
        rows: list[np.ndarray] = []
        for observation in observations:
            camera = self.cameras[observation.camera_id]
            x_norm, y_norm = camera.undistort_pixel(observation.x_px, observation.y_px)
            extrinsic = np.column_stack(
                (camera.rotation_world_to_camera, camera.translation_world_to_camera)
            )
            weight = max(1e-6, observation.confidence) ** 0.5
            rows.append(weight * (x_norm * extrinsic[2] - extrinsic[0]))
            rows.append(weight * (y_norm * extrinsic[2] - extrinsic[1]))
        try:
            _, _, vh = np.linalg.svd(np.asarray(rows, dtype=np.float64), full_matrices=False)
        except np.linalg.LinAlgError:
            return None
        homogeneous = vh[-1]
        if abs(float(homogeneous[3])) < 1e-10:
            return None
        point = homogeneous[:3] / homogeneous[3]
        if not np.isfinite(point).all():
            return None
        for observation in observations:
            camera = self.cameras[observation.camera_id]
            camera_point = (
                camera.rotation_world_to_camera @ point.reshape(3, 1)
                + camera.translation_world_to_camera
            )
            if float(camera_point[2, 0]) <= 1e-8:
                return None
        return point

    def triangulate_poses(self, poses: Mapping[str, Pose2D]) -> Pose3D:
        """Triangulate matching named landmarks from synchronized per-camera poses."""
        if len(poses) < 2:
            return Pose3D(timestamp=0.0, landmarks=())
        camera_timestamps = [pose.timestamp for pose in poses.values()]
        if max(camera_timestamps) - min(camera_timestamps) > (
            self.maximum_timestamp_skew_seconds
        ):
            return Pose3D(timestamp=median(camera_timestamps), landmarks=())

        observations_by_name: dict[str, list[LandmarkObservation]] = {}
        for camera_id, pose in poses.items():
            camera = self.cameras.get(camera_id)
            if camera is None:
                continue
            for landmark in pose.landmarks:
                if not (isfinite(landmark.x) and isfinite(landmark.y)):
                    continue
                observations_by_name.setdefault(landmark.name, []).append(
                    LandmarkObservation(
                        camera_id=camera_id,
                        x_px=landmark.x * camera.image_width,
                        y_px=landmark.y * camera.image_height,
                        confidence=landmark.visibility,
                        timestamp=pose.timestamp,
                    )
                )

        result = []
        for name, observations in observations_by_name.items():
            landmark = self.triangulate_landmark(name, observations)
            if landmark is not None:
                result.append(landmark)
        return Pose3D(
            timestamp=median(camera_timestamps),
            landmarks=tuple(sorted(result, key=lambda item: item.name)),
        )


def latest_frames_are_synchronized(
    timestamps: Mapping[str, float], maximum_skew_seconds: float = 0.04
) -> bool:
    """Return whether all configured cameras have fresh timestamps in one time window."""
    if len(timestamps) < 2 or maximum_skew_seconds < 0:
        return False
    values = tuple(timestamps.values())
    if not all(isfinite(value) for value in values):
        return False
    return max(values) - min(values) <= maximum_skew_seconds
