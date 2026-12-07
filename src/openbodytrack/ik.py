"""Reusable inverse-kinematics primitives.

The solver operates on arbitrary 3D joint chains. Skeleton topology and landmark
adapters live in separate modules so hand, body, and custom rigs can share it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import sqrt
from statistics import median

Vec3 = tuple[float, float, float]


def _distance(a: Vec3, b: Vec3) -> float:
    return sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _unit(vector: Vec3, fallback: Vec3 = (1.0, 0.0, 0.0)) -> Vec3:
    length = sqrt(sum(value * value for value in vector))
    if length < 1e-9:
        return fallback
    return tuple(value / length for value in vector)  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class Bone:
    """A directed parent-child edge in a reusable skeleton definition."""

    parent: str
    child: str
    length_ratio: float | None = None
    minimum_length: float | None = None
    maximum_length: float | None = None


@dataclass(frozen=True, slots=True)
class SkeletonDefinition:
    """Named joint topology; it contains no camera- or GUI-specific logic."""

    name: str
    joints: tuple[str, ...]
    bones: tuple[Bone, ...]
    root: str
    scale_joints: tuple[str, str] | None = None


@dataclass(frozen=True, slots=True)
class JointObservation:
    position: Vec3
    confidence: float = 1.0
    observed: bool = True


@dataclass(frozen=True, slots=True)
class SkeletonPose3D:
    timestamp: float
    joints: dict[str, JointObservation]
    coordinate_space: str = "model_relative"


@dataclass(frozen=True, slots=True)
class BoneRatioProfile:
    """Robust per-bone ratios relative to a changing skeleton scale."""

    ratios: dict[tuple[str, str], float]
    sample_count: int
    reference_bone: tuple[str, str]


def estimate_bone_ratio_profile(
    definition: SkeletonDefinition,
    frames: Iterable[dict[str, Vec3]],
    reference_bone: tuple[str, str],
) -> BoneRatioProfile:
    """Estimate median bone/reference-scale ratios from valid pose samples."""
    samples: dict[tuple[str, str], list[float]] = {
        (bone.parent, bone.child): [] for bone in definition.bones
    }
    valid_frames = 0
    for frame in frames:
        if reference_bone[0] not in frame or reference_bone[1] not in frame:
            continue
        scale = _distance(frame[reference_bone[0]], frame[reference_bone[1]])
        if scale < 1e-8:
            continue
        valid_frames += 1
        for bone in definition.bones:
            key = (bone.parent, bone.child)
            if bone.parent in frame and bone.child in frame:
                length = _distance(frame[bone.parent], frame[bone.child])
                if length > 1e-8:
                    samples[key].append(length / scale)
    ratios = {key: median(values) for key, values in samples.items() if values}
    return BoneRatioProfile(ratios, valid_frames, reference_bone)


def solve_fabrik(
    points: Sequence[Vec3],
    lengths: Sequence[float],
    target: Vec3,
    iterations: int = 12,
    tolerance: float = 1e-5,
) -> list[Vec3]:
    """Solve one fixed-root chain with FABRIK while preserving segment lengths.

    The root remains anchored. If the target is outside the reachable radius,
    the chain extends toward it without inventing a bend.
    """
    if len(points) < 2 or len(lengths) != len(points) - 1:
        raise ValueError("A chain needs N points and exactly N-1 segment lengths.")
    if any(length <= 0 for length in lengths):
        raise ValueError("Bone lengths must be positive.")

    result = [tuple(map(float, point)) for point in points]
    root = result[0]
    total_length = sum(lengths)
    root_target = _distance(root, target)

    if root_target >= total_length:
        direction = _unit(tuple(target[i] - root[i] for i in range(3)))
        result = [root]
        for length in lengths:
            previous = result[-1]
            result.append(tuple(previous[i] + direction[i] * length for i in range(3)))
        return result

    for _ in range(max(1, iterations)):
        result[-1] = target
        for index in range(len(result) - 2, -1, -1):
            direction = _unit(tuple(result[index][axis] - result[index + 1][axis]
                                    for axis in range(3)))
            result[index] = tuple(
                result[index + 1][axis] + direction[axis] * lengths[index]
                for axis in range(3)
            )
        result[0] = root
        for index in range(len(result) - 1):
            direction = _unit(tuple(result[index + 1][axis] - result[index][axis]
                                    for axis in range(3)))
            result[index + 1] = tuple(
                result[index][axis] + direction[axis] * lengths[index]
                for axis in range(3)
            )
        if abs(_distance(result[-1], target)) <= tolerance:
            break
    return result
