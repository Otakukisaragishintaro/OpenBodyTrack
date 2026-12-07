"""MediaPipe hand adapter for confidence-conservative, soft 3D bone constraints.

The adapter never treats a learned ratio as an exact anatomical measurement.
It applies small, bounded corrections to the observed pose and leaves the raw
MediaPipe landmarks untouched. Coordinates are model-relative, not metric.
"""
from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median
from time import perf_counter

import numpy as np

from openbodytrack.ik import Vec3

FINGER_CHAINS: tuple[tuple[int, int, int, int], ...] = (
    (1, 2, 3, 4),       # thumb
    (5, 6, 7, 8),       # index
    (9, 10, 11, 12),    # middle
    (13, 14, 15, 16),   # ring
    (17, 18, 19, 20),   # pinky
)
PALM_SCALE_JOINTS = (5, 17)


@dataclass(frozen=True, slots=True)
class HandIKResult:
    image_points: tuple[tuple[float, float], ...]
    world_points: tuple[Vec3, ...]
    calibrated: bool
    calibration_samples: int
    solve_ms: float
    max_ratio_error_before: float | None
    max_ratio_error_after: float | None
    max_correction_ratio: float = 0.0


def _xyz(landmark: object) -> Vec3:
    return (float(landmark.x), float(landmark.y), float(landmark.z))


def _xy(landmark: object) -> tuple[float, float]:
    return (float(landmark.x), float(landmark.y))


def _distance(a: Vec3, b: Vec3) -> float:
    return float(np.linalg.norm(np.asarray(a, dtype=np.float64) -
                                np.asarray(b, dtype=np.float64)))


class HandIKSolver:
    """Per-hand scale-normalized soft constraints with bounded corrections.

    Ratios are estimated from multiple samples relative to palm width. During
    solving, each observed bone direction is preserved and its length is nudged
    only slightly toward the learned ratio. This avoids FABRIK forcing a noisy
    or incorrect calibration onto every joint in a finger chain.
    """

    def __init__(
        self,
        calibration_frames: int = 20,
        iterations: int = 12,
        constraint_strength: float = 0.15,
        max_correction_palm_ratio: float = 0.035,
    ) -> None:
        if calibration_frames < 5:
            raise ValueError("calibration_frames must be at least 5")
        if not 0.0 <= constraint_strength <= 0.5:
            raise ValueError("constraint_strength must be between 0 and 0.5")
        if not 0.0 < max_correction_palm_ratio <= 0.1:
            raise ValueError("max_correction_palm_ratio must be in (0, 0.1]")
        self.calibration_frames = calibration_frames
        self.iterations = iterations  # retained for API compatibility
        self.constraint_strength = constraint_strength
        self.max_correction_palm_ratio = max_correction_palm_ratio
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
        if key in self._profiles:
            return
        palm_width = _distance(world[5], world[17])
        if not np.isfinite(palm_width) or palm_width < 1e-5:
            return

        ratios: dict[tuple[int, int], float] = {}
        for chain in FINGER_CHAINS:
            for parent, child in itertools.pairwise(chain):
                length = _distance(world[parent], world[child])
                ratio = length / palm_width
                # Reject degenerate points and implausible single-frame outliers.
                if np.isfinite(ratio) and 0.04 <= ratio <= 0.85:
                    ratios[(parent, child)] = ratio
        if len(ratios) < 10:
            return

        samples = self._samples.setdefault(key, [])
        # Once a few samples exist, reject frames that disagree broadly with
        # the current robust profile (e.g. a transient landmark collapse).
        if len(samples) >= 3:
            common = set.intersection(*(set(sample) for sample in samples[-9:])) & set(ratios)
            if len(common) >= 10:
                reference = {
                    bone: median(sample[bone] for sample in samples[-9:])
                    for bone in common
                }
                deviations = [
                    abs(ratios[bone] - reference[bone]) / max(reference[bone], 1e-6)
                    for bone in common
                ]
                if median(deviations) > 0.30:
                    return

        samples.append(ratios)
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
        sample_count = len(self._samples.get(key, []))

        if not profile:
            return HandIKResult(
                raw_image, tuple(raw_world), False, sample_count,
                (perf_counter() - started) * 1000.0, None, None,
            )

        palm_width = _distance(raw_world[5], raw_world[17])
        if not np.isfinite(palm_width) or palm_width < 1e-5:
            return HandIKResult(
                raw_image, tuple(raw_world), True, sample_count,
                (perf_counter() - started) * 1000.0, None, None,
            )

        corrected = list(raw_world)
        errors_before: list[float] = []
        errors_after: list[float] = []
        max_correction = 0.0
        max_step = self.max_correction_palm_ratio * palm_width

        # Preserve the observed bend direction. Each child joint receives only
        # a bounded, low-gain correction; no chain-wide exact-length solve.
        for chain in FINGER_CHAINS:
            for parent, child in itertools.pairwise(chain):
                ratio = profile.get((parent, child))
                if ratio is None:
                    continue
                expected = ratio * palm_width
                vector = np.asarray(corrected[child]) - np.asarray(corrected[parent])
                current = float(np.linalg.norm(vector))
                if not np.isfinite(current) or current < 1e-6:
                    continue

                errors_before.append(abs(current / palm_width - ratio))
                requested = (expected - current) * self.constraint_strength
                delta = float(np.clip(requested, -max_step, max_step))
                corrected[child] = tuple(
                    float(value) for value in
                    (np.asarray(corrected[child]) + vector / current * delta)
                )
                max_correction = max(max_correction, abs(delta) / palm_width)
                updated = _distance(corrected[parent], corrected[child])
                errors_after.append(abs(updated / palm_width - ratio))

        # Map only the small 3D deltas back to image space. Ridge regularization
        # avoids an unstable affine fit when landmarks are nearly coplanar.
        raw_array = np.asarray(raw_world, dtype=np.float64)
        corrected_array = np.asarray(corrected, dtype=np.float64)
        centered = raw_array - raw_array.mean(axis=0, keepdims=True)
        image_array = np.asarray(raw_image, dtype=np.float64)
        image_center = image_array.mean(axis=0, keepdims=True)
        design = np.column_stack((centered, np.ones(len(centered))))
        regularizer = np.eye(design.shape[1], dtype=np.float64) * 1e-5
        regularizer[-1, -1] = 0.0
        coefficients = np.linalg.solve(design.T @ design + regularizer,
                                       design.T @ (image_array - image_center))
        projected = image_array + (corrected_array - raw_array) @ coefficients[:3, :]

        return HandIKResult(
            image_points=tuple((float(point[0]), float(point[1])) for point in projected),
            world_points=tuple(corrected),
            calibrated=True,
            calibration_samples=sample_count,
            solve_ms=(perf_counter() - started) * 1000.0,
            max_ratio_error_before=max(errors_before) if errors_before else None,
            max_ratio_error_after=max(errors_after) if errors_after else None,
            max_correction_ratio=max_correction,
        )
