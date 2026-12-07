"""SteamVR physical-device discovery and pose polling via the OpenVR client API.

The optional `openvr` binding is imported lazily. The provider can therefore
be imported and unit-tested on machines without SteamVR or VR hardware.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from math import isfinite, sqrt
from time import monotonic
from typing import Any

from openbodytrack.devices import (
    DeviceObservation,
    DeviceRole,
    ObservationSource,
    TrackingStatus,
)

STEAMVR_COORDINATE_SPACE = "steamvr_standing_meters"
logger = logging.getLogger(__name__)


class SteamVRDependencyError(RuntimeError):
    """Raised when the optional Python OpenVR binding is not installed."""


class SteamVRConnectionError(RuntimeError):
    """Raised when the SteamVR runtime cannot be initialized or queried."""


Vec3 = tuple[float, float, float]
Quaternion = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class SteamVRDeviceSnapshot:
    """One SteamVR device as seen during a single poll.

    Partial rotational tracking is exposed in this snapshot, but it is not
    converted to a full DeviceObservation because the latter requires both
    position and orientation to be valid.
    """

    device_index: int
    device_id: str
    device_class: str
    class_code: int
    role: DeviceRole
    connected: bool
    tracking_status: TrackingStatus
    tracking_result: int | None
    pose_valid: bool
    position_valid: bool
    orientation_valid: bool
    position: Vec3 | None
    orientation_xyzw: Quaternion | None
    velocity_meters_per_second: Vec3 | None
    angular_velocity_radians_per_second: Vec3 | None
    manufacturer: str | None
    model: str | None
    serial_number: str | None
    registered_device_type: str | None
    controller_type: str | None
    battery_fraction: float | None
    charging: bool | None
    timestamp: float
    coordinate_space: str = STEAMVR_COORDINATE_SPACE

    @property
    def display_name(self) -> str:
        return self.model or self.device_class.replace("_", " ").title()

    def to_observation(self) -> DeviceObservation | None:
        """Convert a complete tracked pose into the shared device data model."""
        if (
            not self.connected
            or not self.position_valid
            or not self.orientation_valid
            or self.position is None
            or self.orientation_xyzw is None
        ):
            return None

        confidence = 1.0 if self.tracking_status is TrackingStatus.TRACKING else 0.6
        return DeviceObservation(
            device_id=self.device_id,
            role=self.role,
            source=ObservationSource.PHYSICAL,
            position=self.position,
            orientation_xyzw=self.orientation_xyzw,
            timestamp=self.timestamp,
            confidence=confidence,
            status=self.tracking_status,
            coordinate_space=self.coordinate_space,
        )


def _as_int(value: Any) -> int:
    """Accept both plain integers and ctypes scalar enum values."""
    return int(value.value if hasattr(value, "value") else value)


def _matrix_to_quaternion_xyzw(matrix: Any) -> Quaternion:
    """Convert an OpenVR 3x3 rotation matrix to a normalized XYZW quaternion."""
    m00, m01, m02 = (float(matrix[0][i]) for i in range(3))
    m10, m11, m12 = (float(matrix[1][i]) for i in range(3))
    m20, m21, m22 = (float(matrix[2][i]) for i in range(3))
    trace = m00 + m11 + m22

    if trace > 0.0:
        scale = sqrt(max(trace + 1.0, 1e-12)) * 2.0
        w = 0.25 * scale
        x = (m21 - m12) / scale
        y = (m02 - m20) / scale
        z = (m10 - m01) / scale
    elif m00 >= m11 and m00 >= m22:
        scale = sqrt(max(1.0 + m00 - m11 - m22, 1e-12)) * 2.0
        w = (m21 - m12) / scale
        x = 0.25 * scale
        y = (m01 + m10) / scale
        z = (m02 + m20) / scale
    elif m11 >= m22:
        scale = sqrt(max(1.0 + m11 - m00 - m22, 1e-12)) * 2.0
        w = (m02 - m20) / scale
        x = (m01 + m10) / scale
        y = 0.25 * scale
        z = (m12 + m21) / scale
    else:
        scale = sqrt(max(1.0 + m22 - m00 - m11, 1e-12)) * 2.0
        w = (m10 - m01) / scale
        x = (m02 + m20) / scale
        y = (m12 + m21) / scale
        z = 0.25 * scale

    norm = sqrt(x * x + y * y + z * z + w * w)
    if not isfinite(norm) or norm < 1e-8:
        raise ValueError("OpenVR returned an invalid rotation matrix")
    return (x / norm, y / norm, z / norm, w / norm)


def _vec3_from_openvr(value: Any) -> Vec3:
    return (float(value.v[0]), float(value.v[1]), float(value.v[2]))


class SteamVRProvider:
    """Discover HMDs/controllers/trackers and poll their standing-space poses.

    This provider is intentionally read-only: it never creates virtual devices,
    changes SteamVR tracker assignments, or synthesizes controller buttons.
    """

    _SUPPORTED_CLASSES = (
        "TrackedDeviceClass_HMD",
        "TrackedDeviceClass_Controller",
        "TrackedDeviceClass_GenericTracker",
        "TrackedDeviceClass_TrackingReference",
    )

    def __init__(
        self,
        openvr_module: Any | None = None,
        tracking_origin: str = "standing",
        battery_refresh_seconds: float = 2.0,
    ) -> None:
        if tracking_origin not in {"standing", "seated"}:
            raise ValueError("tracking_origin must be 'standing' or 'seated'")
        if not isfinite(battery_refresh_seconds) or battery_refresh_seconds < 0:
            raise ValueError("battery_refresh_seconds must be finite and non-negative")

        self._openvr = openvr_module
        self._system: Any | None = None
        self._owns_runtime = False
        self._tracking_origin = tracking_origin
        self.coordinate_space = f"steamvr_{tracking_origin}_meters"
        self._battery_refresh_seconds = battery_refresh_seconds
        self._metadata: dict[int, dict[str, Any]] = {}
        self._battery_cache: dict[int, tuple[float, float | None, bool | None]] = {}

    @property
    def connected(self) -> bool:
        return self._system is not None

    def _load_binding(self) -> Any:
        if self._openvr is not None:
            return self._openvr
        try:
            import openvr
        except (ImportError, OSError) as exc:
            raise SteamVRDependencyError(
                "SteamVR support is optional. Install it with: "
                'pip install -e ".[steamvr]"'
            ) from exc
        self._openvr = openvr
        return openvr

    def connect(self) -> None:
        """Initialize an OpenVR utility client. SteamVR must already be running."""
        if self._system is not None:
            return

        openvr = self._load_binding()
        try:
            if hasattr(openvr, "isRuntimeInstalled") and not openvr.isRuntimeInstalled():
                raise SteamVRConnectionError(
                    "OpenVR runtime was not found. Install and start SteamVR first."
                )
            application_type = openvr.VRApplication_Utility
            self._system = openvr.init(application_type)
            self._owns_runtime = True
        except SteamVRConnectionError:
            raise
        except Exception as exc:
            self._system = None
            raise SteamVRConnectionError(
                "Could not connect to SteamVR. Make sure SteamVR is running, "
                "finish its device setup, and try again. "
                f"OpenVR reported: {exc}"
            ) from exc

        if self._system is None:
            try:
                self._system = openvr.VRSystem()
            except Exception as exc:
                self.close()
                raise SteamVRConnectionError(
                    f"SteamVR initialized but IVRSystem was unavailable: {exc}"
                ) from exc

    def close(self) -> None:
        """Release the OpenVR client session if this provider created it."""
        if self._owns_runtime and self._openvr is not None:
            try:
                self._openvr.shutdown()
            except self._runtime_exception_types() as exc:
                # Shutdown should not mask the original application error.
                logger.debug("OpenVR shutdown raised an error: %s", exc, exc_info=True)
        self._system = None
        self._owns_runtime = False
        self._metadata.clear()
        self._battery_cache.clear()

    def _runtime_exception_types(self) -> tuple[type[Exception], ...]:
        """Return expected binding/runtime exceptions without swallowing process errors."""
        exception_types: list[type[Exception]] = [
            OSError, RuntimeError, ValueError, TypeError, AttributeError, OverflowError
        ]
        error_type = getattr(
            getattr(self._openvr, "error_code", None), "OpenVRError", None
        )
        if isinstance(error_type, type) and issubclass(error_type, Exception):
            exception_types.append(error_type)
        return tuple(exception_types)

    def _constant(self, name: str, default: int = 0) -> int:
        return _as_int(getattr(self._openvr, name, default))

    def _read_string_property(self, index: int, property_name: str) -> str | None:
        prop = getattr(self._openvr, property_name, None)
        if prop is None:
            return None
        try:
            value = self._system.getStringTrackedDeviceProperty(index, prop)
        except self._runtime_exception_types() as exc:
            logger.debug(
                "OpenVR string property read failed index=%d property=%s: %s",
                index, property_name, exc, exc_info=True,
            )
            return None
        text = str(value).strip()
        return text or None

    def _read_controller_role(self, index: int) -> DeviceRole:
        left_value = self._constant("TrackedControllerRole_LeftHand", 1)
        right_value = self._constant("TrackedControllerRole_RightHand", 2)
        role_value: int | None = None

        role_property = getattr(self._openvr, "Prop_ControllerRoleHint_Int32", None)
        if role_property is not None:
            try:
                role_value = _as_int(
                    self._system.getInt32TrackedDeviceProperty(index, role_property)
                )
            except self._runtime_exception_types() as exc:
                logger.debug(
                    "OpenVR controller role property failed index=%d: %s",
                    index, exc, exc_info=True,
                )
                role_value = None

        # The controller-role query is retained as a fallback for runtimes or
        # devices that do not expose a usable role-hint property.
        if role_value not in (left_value, right_value):
            try:
                role_value = _as_int(
                    self._system.getControllerRoleForTrackedDeviceIndex(index)
                )
            except self._runtime_exception_types() as exc:
                logger.debug(
                    "OpenVR controller role query failed index=%d: %s",
                    index, exc, exc_info=True,
                )
                role_value = None

        if role_value == left_value:
            return DeviceRole.LEFT_CONTROLLER
        if role_value == right_value:
            return DeviceRole.RIGHT_CONTROLLER
        return DeviceRole.UNASSIGNED_CONTROLLER

    def _class_and_role(self, class_code: int, index: int) -> tuple[str, DeviceRole] | None:
        classes = (
            ("TrackedDeviceClass_HMD", DeviceRole.HMD),
            ("TrackedDeviceClass_Controller", DeviceRole.UNASSIGNED_CONTROLLER),
            ("TrackedDeviceClass_GenericTracker", DeviceRole.GENERIC_TRACKER),
            ("TrackedDeviceClass_TrackingReference", DeviceRole.TRACKING_REFERENCE),
        )
        for class_name, role in classes:
            if class_code == self._constant(class_name, -1):
                if role is DeviceRole.UNASSIGNED_CONTROLLER:
                    role = self._read_controller_role(index)
                return class_name.removeprefix("TrackedDeviceClass_").lower(), role
        return None

    def _read_metadata(self, index: int, class_code: int) -> dict[str, Any] | None:
        class_and_role = self._class_and_role(class_code, index)
        if class_and_role is None:
            return None
        class_name, role = class_and_role
        serial = self._read_string_property(index, "Prop_SerialNumber_String")
        return {
            "class_code": class_code,
            "device_class": class_name,
            "role": role,
            "serial_number": serial,
            "device_id": f"openvr:{serial}" if serial else f"openvr:index:{index}",
            "manufacturer": self._read_string_property(index, "Prop_ManufacturerName_String"),
            "model": self._read_string_property(index, "Prop_ModelNumber_String"),
            "registered_device_type": self._read_string_property(
                index, "Prop_RegisteredDeviceType_String"
            ),
            "controller_type": self._read_string_property(index, "Prop_ControllerType_String"),
        }

    def _read_battery(self, index: int, now: float) -> tuple[float | None, bool | None]:
        cached = self._battery_cache.get(index)
        if cached is not None and now - cached[0] < self._battery_refresh_seconds:
            return cached[1], cached[2]

        battery: float | None = None
        charging: bool | None = None
        supports_battery_prop = getattr(
            self._openvr, "Prop_DeviceProvidesBatteryStatus_Bool", None
        )
        battery_prop = getattr(self._openvr, "Prop_DeviceBatteryPercentage_Float", None)
        charging_prop = getattr(self._openvr, "Prop_DeviceIsCharging_Bool", None)

        if supports_battery_prop is not None and battery_prop is not None:
            try:
                supports_battery = bool(
                    self._system.getBoolTrackedDeviceProperty(index, supports_battery_prop)
                )
            except self._runtime_exception_types() as exc:
                logger.debug(
                    "OpenVR battery capability query failed index=%d: %s",
                    index, exc, exc_info=True,
                )
                supports_battery = False
            if supports_battery:
                try:
                    value = float(self._system.getFloatTrackedDeviceProperty(index, battery_prop))
                    if isfinite(value) and 0.0 <= value <= 1.0:
                        battery = value
                except self._runtime_exception_types() as exc:
                    logger.debug(
                        "OpenVR battery level query failed index=%d: %s",
                        index, exc, exc_info=True,
                    )
                if charging_prop is not None:
                    try:
                        charging = bool(
                            self._system.getBoolTrackedDeviceProperty(index, charging_prop)
                        )
                    except self._runtime_exception_types() as exc:
                        logger.debug(
                            "OpenVR charging state query failed index=%d: %s",
                            index, exc, exc_info=True,
                        )

        self._battery_cache[index] = (now, battery, charging)
        return battery, charging

    def poll(self, now: float | None = None) -> tuple[SteamVRDeviceSnapshot, ...]:
        """Return current and previously-known disconnected device snapshots."""
        if self._system is None:
            self.connect()
        assert self._system is not None

        timestamp = monotonic() if now is None else float(now)
        if not isfinite(timestamp):
            raise ValueError("now must be finite")

        origin_name = (
            "TrackingUniverseStanding"
            if self._tracking_origin == "standing"
            else "TrackingUniverseSeated"
        )
        origin = self._constant(origin_name, 1 if self._tracking_origin == "standing" else 0)

        try:
            # Pass a non-ctypes placeholder so pyopenvr allocates and returns the
            # full TrackedDevicePose_t array. Passing None requests a null buffer.
            poses = self._system.getDeviceToAbsoluteTrackingPose(origin, 0.0, [])
        except Exception as exc:
            raise SteamVRConnectionError(f"Could not read SteamVR device poses: {exc}") from exc

        invalid_class = self._constant("TrackedDeviceClass_Invalid", 0)
        running_ok = self._constant("TrackingResult_Running_OK", 200)
        running_out_of_range = self._constant("TrackingResult_Running_OutOfRange", 201)
        rotation_only = self._constant("TrackingResult_Fallback_RotationOnly", 300)
        maximum = self._constant("k_unMaxTrackedDeviceCount", len(poses))
        snapshots: list[SteamVRDeviceSnapshot] = []

        for index in range(min(maximum, len(poses))):
            try:
                class_code = _as_int(self._system.getTrackedDeviceClass(index))
                connected = bool(self._system.isTrackedDeviceConnected(index))
            except self._runtime_exception_types() as exc:
                logger.debug(
                    "Skipping OpenVR device slot index=%d after query failure: %s",
                    index, exc, exc_info=True,
                )
                continue

            metadata = self._metadata.get(index)
            if class_code != invalid_class:
                if metadata is None or metadata["class_code"] != class_code:
                    metadata = self._read_metadata(index, class_code)
                    if metadata is None:
                        self._metadata.pop(index, None)
                        continue
                    self._metadata[index] = metadata
                elif metadata["device_class"] == "controller":
                    # Hand role may change when the user swaps controller hands.
                    metadata["role"] = self._read_controller_role(index)
            elif metadata is None:
                continue

            if not connected:
                snapshots.append(
                    SteamVRDeviceSnapshot(
                        device_index=index,
                        device_id=metadata["device_id"],
                        device_class=metadata["device_class"],
                        class_code=metadata["class_code"],
                        role=metadata["role"],
                        connected=False,
                        tracking_status=TrackingStatus.DISCONNECTED,
                        tracking_result=None,
                        pose_valid=False,
                        position_valid=False,
                        orientation_valid=False,
                        position=None,
                        orientation_xyzw=None,
                        velocity_meters_per_second=None,
                        angular_velocity_radians_per_second=None,
                        manufacturer=metadata["manufacturer"],
                        model=metadata["model"],
                        serial_number=metadata["serial_number"],
                        registered_device_type=metadata["registered_device_type"],
                        controller_type=metadata["controller_type"],
                        battery_fraction=None,
                        charging=None,
                        timestamp=timestamp,
                        coordinate_space=self.coordinate_space,
                    )
                )
                continue

            battery, charging = self._read_battery(index, timestamp)
            pose = poses[index]
            pose_valid = bool(pose.bPoseIsValid)
            tracking_result = _as_int(pose.eTrackingResult)
            position_valid = pose_valid and tracking_result in (running_ok, running_out_of_range)
            orientation_valid = pose_valid and tracking_result in (
                running_ok, running_out_of_range, rotation_only
            )

            position: Vec3 | None = None
            orientation: Quaternion | None = None
            velocity: Vec3 | None = None
            angular_velocity: Vec3 | None = None
            if position_valid or orientation_valid:
                matrix = pose.mDeviceToAbsoluteTracking.m
                if position_valid:
                    candidate_position = (
                        float(matrix[0][3]),
                        float(matrix[1][3]),
                        float(matrix[2][3]),
                    )
                    if all(isfinite(value) for value in candidate_position):
                        position = candidate_position
                        velocity = _vec3_from_openvr(pose.vVelocity)
                        angular_velocity = _vec3_from_openvr(pose.vAngularVelocity)
                    else:
                        position_valid = False
                if orientation_valid:
                    try:
                        orientation = _matrix_to_quaternion_xyzw(matrix)
                    except ValueError:
                        orientation_valid = False

            if position_valid and orientation_valid:
                status = (
                    TrackingStatus.TRACKING
                    if tracking_result == running_ok
                    else TrackingStatus.DEGRADED
                )
            elif orientation_valid:
                status = TrackingStatus.DEGRADED
            else:
                status = TrackingStatus.LOST

            snapshots.append(
                SteamVRDeviceSnapshot(
                    device_index=index,
                    device_id=metadata["device_id"],
                    device_class=metadata["device_class"],
                    class_code=metadata["class_code"],
                    role=metadata["role"],
                    connected=True,
                    tracking_status=status,
                    tracking_result=tracking_result,
                    pose_valid=pose_valid,
                    position_valid=position_valid,
                    orientation_valid=orientation_valid,
                    position=position,
                    orientation_xyzw=orientation,
                    velocity_meters_per_second=velocity,
                    angular_velocity_radians_per_second=angular_velocity,
                    manufacturer=metadata["manufacturer"],
                    model=metadata["model"],
                    serial_number=metadata["serial_number"],
                    registered_device_type=metadata["registered_device_type"],
                    controller_type=metadata["controller_type"],
                    battery_fraction=battery,
                    charging=charging,
                    timestamp=timestamp,
                    coordinate_space=self.coordinate_space,
                )
            )

        return tuple(snapshots)

    def poll_observations(self, now: float | None = None) -> tuple[DeviceObservation, ...]:
        """Convenience API returning only complete poses for the shared device layer."""
        observations = []
        for device in self.poll(now=now):
            observation = device.to_observation()
            if observation is not None:
                observations.append(observation)
        return tuple(observations)
