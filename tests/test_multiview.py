import cv2
import numpy as np
import pytest

from openbodytrack.multiview import (
    CameraModel,
    LandmarkObservation,
    MultiViewTriangulator,
    latest_frames_are_synchronized,
)


def _camera(camera_id: str, translation_x: float) -> CameraModel:
    return CameraModel(
        camera_id=camera_id,
        image_width=640,
        image_height=480,
        camera_matrix=np.asarray(
            [[800.0, 0.0, 320.0], [0.0, 800.0, 240.0], [0.0, 0.0, 1.0]]
        ),
        distortion_coefficients=np.zeros(5),
        rotation_world_to_camera=np.eye(3),
        translation_world_to_camera=np.asarray([translation_x, 0.0, 0.0]),
    )


def _observe(camera: CameraModel, point: np.ndarray, timestamp: float = 1.0):
    projected = camera.project(point)
    assert projected is not None
    return LandmarkObservation(camera.camera_id, *projected, 0.99, timestamp)


def test_two_camera_triangulation_recovers_world_point():
    cameras = {"front": _camera("front", 0.0), "side": _camera("side", -1.0)}
    expected = np.asarray([0.2, -0.1, 3.5])
    observations = [_observe(camera, expected) for camera in cameras.values()]

    result = MultiViewTriangulator(cameras).triangulate_landmark("left_ankle", observations)

    assert result is not None
    assert result.position == pytest.approx(tuple(expected), abs=1e-5)
    assert result.camera_ids == ("front", "side")
    assert result.reprojection_error_px < 1e-5


def test_three_camera_solver_rejects_one_bad_view():
    cameras = {
        "front": _camera("front", 0.0),
        "left": _camera("left", -1.0),
        "right": _camera("right", 1.0),
    }
    expected = np.asarray([0.1, 0.15, 4.0])
    observations = [_observe(camera, expected) for camera in cameras.values()]
    bad = observations[-1]
    observations[-1] = LandmarkObservation(
        bad.camera_id, bad.x_px + 90.0, bad.y_px - 60.0, bad.confidence, bad.timestamp
    )

    result = MultiViewTriangulator(cameras).triangulate_landmark("nose", observations)

    assert result is not None
    assert result.position == pytest.approx(tuple(expected), abs=1e-4)
    assert "right" not in result.camera_ids


def test_triangulation_rejects_unsynchronized_observations():
    cameras = {"front": _camera("front", 0.0), "side": _camera("side", -1.0)}
    point = np.asarray([0.0, 0.0, 3.0])
    observations = [
        _observe(cameras["front"], point, 1.0),
        _observe(cameras["side"], point, 1.2),
    ]

    assert MultiViewTriangulator(cameras).triangulate_landmark("nose", observations) is None


def test_latest_frame_synchronization_checks_all_cameras():
    assert latest_frames_are_synchronized({"front": 1.0, "left": 1.02, "right": 1.03})
    assert not latest_frames_are_synchronized({"front": 1.0, "left": 1.02, "right": 1.08})
    assert not latest_frames_are_synchronized({"front": 1.0})
