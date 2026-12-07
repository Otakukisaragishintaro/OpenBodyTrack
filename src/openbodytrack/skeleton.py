"""Backend-independent 2D landmark data model."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Landmark2D:
    name: str
    x: float  # normalized image coordinate [0, 1]
    y: float  # normalized image coordinate [0, 1]
    z: float  # model-relative depth, not calibrated world depth
    visibility: float


@dataclass(frozen=True, slots=True)
class Pose2D:
    timestamp: float
    landmarks: tuple[Landmark2D, ...]

    @classmethod
    def from_iterable(cls, timestamp: float, landmarks: Iterable[Landmark2D]) -> "Pose2D":
        return cls(timestamp=timestamp, landmarks=tuple(landmarks))
