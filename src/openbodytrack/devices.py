"""Hardware-independent observations and physical/virtual device arbitration.

This module deliberately has no SteamVR, OpenXR, camera, or GUI dependency.
Providers publish normalized pose observations; this layer selects exactly one
pose source for each VR role. Camera observations can drive virtual devices only
when no usable physical device owns that role.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import TypeAlias

Vec3: TypeAlias = tuple[float, float, float]
Quaternion: TypeAlias = tuple[float, float, float, float]


class DeviceRole(str, Enum):
    """Logical VR role, independent of the physical device model."""

    HMD = "hmd"
    LEFT_CONTROLLER = "left_controller"
    RIGHT_CONTROLLER = "right_controller"
    UNASSIGNED_CONTROLLER = "unassigned_controller"
    GENERIC_TRACKER = "generic_tracker"
    TRACKING_REFERENCE = "tracking_reference"
    CHEST = "chest"
    WAIST = "waist"
    LEFT_ELBOW = "left_elbow"
    RIGHT_ELBOW = "right_elbow"
    LEFT_KNEE = "left_knee"
    RIGHT_KNEE = "right_knee"
    LEFT_FOOT = "left_foot"
    RIGHT_FOOT = "right_foot"


class ObservationSource(str, Enum):
    """Where a pose observation originated."""

    PHYSICAL = "physical"
    CAMERA = "camera"


class TrackingStatus(str, Enum):
    TRACKING = "tracking"
    DEGRADED = "degraded"
    LOST = "lost"
    DISCONNECTED = "disconnected"


class OutputKind(str, Enum):
    PHYSICAL = "physical"
    VIRTUAL = "virtual"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DeviceObservation:
    """One pose observation in a named, shared coordinate space.

    Timestamps must use the same monotonic clock as DeviceManager.resolve().
    Position units are defined by coordinate_space; do not label model-relative
    coordinates as meters unless the upstream provider has calibrated them.
    """

    device_id: str
    role: DeviceRole
    source: ObservationSource
    position: Vec3
    orientation_xyzw: Quaternion
    timestamp: float
    confidence: float = 1.0
    status: TrackingStatus = TrackingStatus.TRACKING
    coordinate_space: str = "tracking_world"

    def __post_init__(self) -> None:
        if not isinstance(self.device_id, str) or not self.device_id.strip():
            raise ValueError("device_id must not be empty")
        if not isinstance(self.coordinate_space, str) or not self.coordinate_space.strip():
            raise ValueError("coordinate_space must not be empty")

        object.__setattr__(self, "role", DeviceRole(self.role))
        object.__setattr__(self, "source", ObservationSource(self.source))
        object.__setattr__(self, "status", TrackingStatus(self.status))

        if len(self.position) != 3 or not all(isfinite(float(v)) for v in self.position):
            raise ValueError("position must contain three finite values")
        if len(self.orientation_xyzw) != 4 or not all(
            isfinite(float(v)) for v in self.orientation_xyzw
        ):
            raise ValueError("orientation_xyzw must contain four finite values")
        if not isfinite(self.timestamp):
            raise ValueError("timestamp must be finite")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")

        norm = sum(float(v) * float(v) for v in self.orientation_xyzw) ** 0.5
        if not isfinite(norm) or norm < 1e-8:
            raise ValueError("orientation quaternion must have a finite, non-zero norm")
        object.__setattr__(
            self,
            "orientation_xyzw",
            tuple(float(v) / norm for v in self.orientation_xyzw),
        )
        object.__setattr__(self, "position", tuple(float(v) for v in self.position))


@dataclass(frozen=True, slots=True)
class DevicePolicy:
    """Role arbitration policy. Physical tracking wins by default."""

    max_observation_age_seconds: float = 0.20
    max_future_skew_seconds: float = 0.05
    minimum_physical_confidence: float = 0.0
    minimum_camera_confidence: float = 0.35
    prefer_physical: bool = True
    allow_camera_fallback: bool = True

    def __post_init__(self) -> None:
        numeric = (
            self.max_observation_age_seconds,
            self.max_future_skew_seconds,
            self.minimum_physical_confidence,
            self.minimum_camera_confidence,
        )
        if not all(isfinite(value) for value in numeric):
            raise ValueError("device policy numeric values must be finite")
        if self.max_observation_age_seconds <= 0:
            raise ValueError("max_observation_age_seconds must be positive")
        if self.max_future_skew_seconds < 0:
            raise ValueError("max_future_skew_seconds must not be negative")
        for name in ("minimum_physical_confidence", "minimum_camera_confidence"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class ResolvedDevice:
    """Chosen source for one role, ready for a later output adapter."""

    role: DeviceRole
    observation: DeviceObservation | None
    output_kind: OutputKind
    age_seconds: float | None
    reason: str

    @property
    def available(self) -> bool:
        return self.observation is not None


class DeviceManager:
    """Select one physical or camera-driven virtual pose per logical role.

    This is intentionally pose arbitration only. Controller buttons, trigger /
    grip synthesis, SteamVR registration, and OpenXR runtime integration belong
    to separate adapters and must not be inferred from a pose observation.
    """

    def __init__(self, policy: DevicePolicy | None = None) -> None:
        self.policy = policy or DevicePolicy()

    def resolve(
        self,
        role: DeviceRole,
        observations: Iterable[DeviceObservation],
        now: float,
    ) -> ResolvedDevice:
        role = DeviceRole(role)
        if not isfinite(now):
            raise ValueError("now must be finite")

        candidates: list[tuple[DeviceObservation, float]] = []
        for observation in observations:
            if observation.role is not role:
                continue
            if observation.status not in (TrackingStatus.TRACKING, TrackingStatus.DEGRADED):
                continue

            age = now - observation.timestamp
            if age > self.policy.max_observation_age_seconds:
                continue
            if age < -self.policy.max_future_skew_seconds:
                continue

            minimum = (
                self.policy.minimum_physical_confidence
                if observation.source is ObservationSource.PHYSICAL
                else self.policy.minimum_camera_confidence
            )
            if observation.confidence < minimum:
                continue
            candidates.append((observation, max(0.0, age)))

        if not candidates:
            return ResolvedDevice(
                role=role,
                observation=None,
                output_kind=OutputKind.UNAVAILABLE,
                age_seconds=None,
                reason="no fresh, usable observation for this role",
            )

        physical = [
            item for item in candidates
            if item[0].source is ObservationSource.PHYSICAL
        ]
        camera = [
            item for item in candidates
            if item[0].source is ObservationSource.CAMERA
        ]

        if self.policy.prefer_physical and physical:
            chosen = self._best(physical)
        elif self.policy.allow_camera_fallback and camera:
            chosen = self._best(camera)
        elif physical:
            chosen = self._best(physical)
        else:
            return ResolvedDevice(
                role=role,
                observation=None,
                output_kind=OutputKind.UNAVAILABLE,
                age_seconds=None,
                reason="camera fallback is disabled and no physical device is available",
            )

        observation, age = chosen
        if observation.source is ObservationSource.PHYSICAL:
            return ResolvedDevice(
                role, observation, OutputKind.PHYSICAL, age,
                "fresh physical device owns this role",
            )

        return ResolvedDevice(
            role, observation, OutputKind.VIRTUAL, age,
            "no preferred physical device; camera pose may drive a virtual device",
        )

    @staticmethod
    def _best(
        candidates: list[tuple[DeviceObservation, float]],
    ) -> tuple[DeviceObservation, float]:
        """Prefer full tracking, then confidence, then the freshest sample."""
        return max(
            candidates,
            key=lambda item: (
                item[0].status is TrackingStatus.TRACKING,
                item[0].confidence,
                -item[1],
            ),
        )

    def resolve_all(
        self,
        observations: Iterable[DeviceObservation],
        now: float,
    ) -> dict[DeviceRole, ResolvedDevice]:
        """Resolve all logical roles from one consistent observation snapshot."""
        snapshot = tuple(observations)
        return {role: self.resolve(role, snapshot, now) for role in DeviceRole}
