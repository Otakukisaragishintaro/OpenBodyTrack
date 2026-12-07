"""MediaPipe-hand adapter for the generic 3D IK solver.

Bone lengths are stored as ratios to the current palm width, never as screen pixels.
World landmarks remain model-relative estimates, not calibrated metric measurements.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median
from time import perf_counter

import numpy as np

from openbodytrack.ik import Vec3, solve_fabrik

# Each chain starts at its metacarpophalangeal/base landmark and ends at the fingertip.
FINGER_CHAINS: tuple[tuple[int, int, int, int], ...] = (
    (1, 2, 3, 4),       # thumb
    (5, 6, 7, 8),       # index
    (9, 10, 11, 12),    # middle
    (13, 14, 15, 16),   # ring
    (17, 18, 19, 20),   # pinky
)
PALM_SCALE_JOINTS = (5, 17)  # index MCP to pinky MCP


@dataclass(frozen=True, slots=True)
class HandIKResult:
    image_points: tuple[tuple[float, float], ...]
    world_points: tuple[Vec3, ...]
    calibrated: bool
    calibration_samples: int
    solve_ms: float
    max_ratio_error_before: float | None
    max_ratio_error_after: float | None


def _xyz(landmark: object) -> Vec3:
    return (float(landmark.x), float(landmark.y), float(landmark.z))


def _xy(landmark: object) -> tuple[float, float]:
    return (float(landmark.x), float(landmark.y))


def _distance(a: Vec3, b: Vec3) -> float:
    return float(np.linalg.norm(np.asarray(a, dtype=np.float64) -
                                np.asarray(b, dtype=np.float64)))


class HandIKSolver:
    """Per-hand scale-normalized finger IK with robust online calibration.

    A separate profile is maintained for each handedness label. Profiles are
    learned from multiple frames using median ratios to palm width, so changing
    camera distance does not change the stored proportions.
    """

    def __init__(self, calibration_frames: int = 20, iterations: int = 12) -> None:
        if calibration_frames < 5:
            raise ValueError("calibration_frames must be at least 5")
        self.calibration_frames = calibration_frames
        self.iterations = iterations
        self._samples: dict[str, list[dict[tuple[int, int], float]]] = {}
        self._profiles: dict[str, dict[tuple[int, int], float]] = {}

    @property
    def calibrated_hands(self) -> tuple[str, ...]:
        return tuple(sorted(self._profiles))

    def reset(self, handedness: str | None = None) -> None:
        if handedness is None:
            self._samples.clear()
            self._profiles.clear()
        else:
            self._samples.pop(handedness, None)
            self._profiles.pop(handedness, None)

    def _observe_profile(self, key: str, world: list[Vec3]) -> None:
        # Freeze a profile once calibrated; later occlusions must not corrupt it.
        if key in self._profiles:
            return
        palm_width = _distance(world[PALM_SCALE_JOINTS[0]], world[PALM_SCALE_JOINTS[1]])
        if not np.isfinite(palm_width) or palm_width < 1e-5:
            return
        ratios: dict[tuple[int, int], float] = {}
        for chain in FINGER_CHAINS:
            for parent, child in itertools.pairwise(chain):
                length = _distance(world[parent], world[child])
                if np.isfinite(length) and length > 1e-5:
                    ratios[(parent, child)] = length / palm_width
        if len(ratios) < 10:
            return

        samples = self._samples.setdefault(key, [])
        samples.append(ratios)
        # Bound memory while retaining enough observations for a robust median.
        if len(samples) > 90:
            del samples[:-90]
        if len(samples) >= self.calibration_frames:
            keys = set.intersection(*(set(sample) for sample in samples))
            self._profiles[key] = {
                bone: median(sample[bone] for sample in samples)
                for bone in keys
            }

    def solve(
        self,
        image_landmarks: Iterable[object],
        world_landmarks: Iterable[object],
        handedness: str = "Unknown",
    ) -> HandIKResult:
        started = perf_counter()
        image = list(image_landmarks)
        world_objects = list(world_landmarks)
        if len(image) != 21 or len(world_objects) != 21:
            raise ValueError("MediaPipe Hands must provide exactly 21 image and world landmarks.")

        raw_image = tuple(_xy(point) for point in image)
        raw_world = [_xyz(point) for point in world_objects]
        key = handedness or "Unknown"
        self._observe_profile(key, raw_world)
        profile = self._profiles.get(key)

        if not profile:
            return HandIKResult(
                raw_image, tuple(raw_world), False,
                len(self._samples.get(key, [])),
                (perf_counter() - started) * 1000.0, None, None,
            )

        palm_width = _distance(raw_world[5], raw_world[17])
        if palm_width < 1e-5:
            return HandIKResult(
                raw_image, tuple(raw_world), True,
                len(self._samples.get(key, [])),
                (perf_counter() - started) * 1000.0, None, None,
            )

        corrected = list(raw_world)
        errors_before: list[float] = []
        errors_after: list[float] = []
        for chain in FINGER_CHAINS:
            lengths: list[float] = []
            for parent, child in itertools.pairwise(chain):
                ratio = profile.get((parent, child))
                if ratio is None:
                    break
                expected = ratio * palm_width
                lengths.append(expected)
                errors_before.append(abs(_distance(raw_world[parent], raw_world[child])
                                          / palm_width - ratio))
            if len(lengths) != 3:
                continue
            points = [corrected[index] for index in chain]
            solved = solve_fabrik(
                points, lengths, points[-1], iterations=self.iterations
            )
            for joint_index, point in zip(chain, solved):
                corrected[joint_index] = point
            for parent, child, expected in zip(chain, chain[1:], lengths):
                errors_after.append(abs(_distance(corrected[parent], corrected[child])
                                         - expected) / palm_width)

        # Locally project corrected model-relative 3D points back into image space.
        # This affine fit is for preview only; the corrected 3D points remain available.
        design = np.column_stack((np.asarray(raw_world, dtype=np.float64),
                                  np.ones(len(raw_world))))
        image_xy = np.asarray(raw_image, dtype=np.float64)
        coefficients, *_ = np.linalg.lstsq(design, image_xy, rcond=None)
        projected = np.column_stack((np.asarray(corrected), np.ones(21))) @ coefficients
        image_points = tuple((float(point[0]), float(point[1])) for point in projected)

        return HandIKResult(
            image_points=image_points,
            world_points=tuple(corrected),
            calibrated=True,
            calibration_samples=len(self._samples.get(key, [])),
            solve_ms=(perf_counter() - started) * 1000.0,
            max_ratio_error_before=max(errors_before) if errors_before else None,
            max_ratio_error_after=max(errors_after) if errors_after else None,
        )
