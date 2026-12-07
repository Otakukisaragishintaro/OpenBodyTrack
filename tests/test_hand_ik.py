from types import SimpleNamespace

import numpy as np

from openbodytrack.hand_ik import FINGER_CHAINS, HandIKSolver


def _hand(scale=1.0, perturb=False):
    base = [
        (0.00, 0.00, 0.00),
        (-0.12, 0.18, 0.01), (-0.24, 0.30, 0.02),
        (-0.34, 0.42, 0.02), (-0.43, 0.53, 0.02),
        (0.20, 0.42, 0.00), (0.21, 0.66, 0.01),
        (0.22, 0.86, 0.01), (0.23, 1.04, 0.01),
        (0.04, 0.46, 0.00), (0.04, 0.73, 0.00),
        (0.04, 0.96, 0.00), (0.04, 1.16, 0.00),
        (-0.12, 0.43, 0.00), (-0.13, 0.67, 0.00),
        (-0.14, 0.87, 0.00), (-0.15, 1.05, 0.00),
        (-0.28, 0.37, 0.00), (-0.30, 0.57, 0.00),
        (-0.32, 0.74, 0.00), (-0.34, 0.90, 0.00),
    ]
    world = [tuple(value * scale for value in point) for point in base]
    if perturb:
        point = list(world[7])
        point[0] += 0.18 * scale
        world[7] = tuple(point)
    image = [(0.5 + point[0] * 0.3, 0.8 - point[1] * 0.3) for point in world]
    return (
        [SimpleNamespace(x=x, y=y) for x, y in image],
        [SimpleNamespace(x=x, y=y, z=z) for x, y, z in world],
    )


def test_hand_ik_calibrates_from_multiple_scale_normalized_frames():
    solver = HandIKSolver(calibration_frames=8)
    for _ in range(8):
        image, world = _hand()
        result = solver.solve(image, world, "Right")
    assert result.calibrated
    assert result.calibration_samples >= 8

    image, world = _hand(scale=1.7)
    result = solver.solve(image, world, "Right")
    assert result.calibrated
    assert len(result.image_points) == 21
    assert np.isfinite(np.asarray(result.image_points)).all()
    assert result.max_ratio_error_after is not None
    assert result.max_correction_ratio <= 0.035
    assert len(FINGER_CHAINS) == 5


def test_hand_ik_uses_bounded_soft_corrections_and_preserves_observed_shape():
    solver = HandIKSolver(calibration_frames=5)
    for _ in range(5):
        image, world = _hand()
        solver.solve(image, world, "Right")

    image, world = _hand(perturb=True)
    raw = np.asarray([(point.x, point.y, point.z) for point in world])
    result = solver.solve(image, world, "Right")
    corrected = np.asarray(result.world_points)

    assert result.calibrated
    assert result.max_correction_ratio <= 0.035
    assert np.linalg.norm(corrected[7] - raw[7]) <= 0.035 * 1.01
    # The solver nudges rather than replacing the observed joint pose.
    assert np.linalg.norm(corrected[7] - raw[7]) > 0.0
    assert np.isfinite(corrected).all()


def test_hand_ik_keeps_separate_profiles_for_each_handedness():
    solver = HandIKSolver(calibration_frames=5)
    for _ in range(5):
        image, world = _hand()
        solver.solve(image, world, "Left")
        solver.solve(image, world, "Right")
    assert set(solver.calibrated_hands) == {"Left", "Right"}
    solver.reset("Left")
    assert solver.calibrated_hands == ("Right",)
