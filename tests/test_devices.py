from dataclasses import replace

import pytest

from openbodytrack.devices import (
    DeviceManager,
    DeviceObservation,
    DevicePolicy,
    DeviceRole,
    ObservationSource,
    OutputKind,
    TrackingStatus,
)


def observation(
    role=DeviceRole.HMD,
    source=ObservationSource.PHYSICAL,
    *,
    device_id=None,
    timestamp=10.0,
    confidence=0.9,
    status=TrackingStatus.TRACKING,
):
    return DeviceObservation(
        device_id=device_id or f"{source.value}-{role.value}",
        role=role,
        source=source,
        position=(1.0, 2.0, 3.0),
        orientation_xyzw=(0.0, 0.0, 0.0, 2.0),
        timestamp=timestamp,
        confidence=confidence,
        status=status,
    )


def test_physical_device_wins_over_camera_for_same_role():
    manager = DeviceManager()
    physical = observation(source=ObservationSource.PHYSICAL)
    camera = observation(source=ObservationSource.CAMERA, device_id="camera-hmd")

    result = manager.resolve(DeviceRole.HMD, [camera, physical], now=10.05)

    assert result.observation == physical
    assert result.output_kind is OutputKind.PHYSICAL
    assert result.available
    assert sum(value * value for value in physical.orientation_xyzw) == pytest.approx(1.0)


def test_camera_fills_a_role_when_physical_device_is_missing():
    manager = DeviceManager()
    left_hand = observation(
        role=DeviceRole.LEFT_CONTROLLER,
        source=ObservationSource.CAMERA,
        device_id="camera-left-hand",
    )

    result = manager.resolve(DeviceRole.LEFT_CONTROLLER, [left_hand], now=10.05)

    assert result.observation == left_hand
    assert result.output_kind is OutputKind.VIRTUAL


def test_lost_or_stale_physical_device_does_not_block_camera_fallback():
    manager = DeviceManager()
    lost_physical = observation(status=TrackingStatus.LOST)
    stale_physical = observation(device_id="old-hmd", timestamp=9.0)
    camera = observation(source=ObservationSource.CAMERA, device_id="camera-hmd")

    result = manager.resolve(
        DeviceRole.HMD, [lost_physical, stale_physical, camera], now=10.0
    )

    assert result.observation == camera
    assert result.output_kind is OutputKind.VIRTUAL


def test_physical_device_priority_is_configurable():
    manager = DeviceManager(DevicePolicy(prefer_physical=False))
    physical = observation(confidence=0.45)
    camera = observation(
        source=ObservationSource.CAMERA, device_id="camera-hmd", confidence=0.95
    )

    result = manager.resolve(DeviceRole.HMD, [physical, camera], now=10.0)

    assert result.observation == camera
    assert result.output_kind is OutputKind.VIRTUAL


def test_stale_camera_observation_cannot_create_virtual_device():
    manager = DeviceManager()
    stale_camera = observation(
        source=ObservationSource.CAMERA, timestamp=9.0, device_id="old-camera"
    )

    result = manager.resolve(DeviceRole.HMD, [stale_camera], now=10.0)

    assert result.output_kind is OutputKind.UNAVAILABLE
    assert result.observation is None


def test_camera_fallback_can_be_disabled():
    manager = DeviceManager(DevicePolicy(allow_camera_fallback=False))
    camera = observation(source=ObservationSource.CAMERA, device_id="camera-hmd")

    result = manager.resolve(DeviceRole.HMD, [camera], now=10.0)

    assert result.output_kind is OutputKind.UNAVAILABLE


def test_roles_are_resolved_independently_for_mixed_hardware():
    manager = DeviceManager()
    hmd = observation(role=DeviceRole.HMD, source=ObservationSource.PHYSICAL)
    left = observation(
        role=DeviceRole.LEFT_CONTROLLER,
        source=ObservationSource.PHYSICAL,
        device_id="left-controller",
    )
    right = observation(
        role=DeviceRole.RIGHT_CONTROLLER,
        source=ObservationSource.CAMERA,
        device_id="camera-right-hand",
    )

    results = manager.resolve_all([hmd, left, right], now=10.0)

    assert results[DeviceRole.HMD].output_kind is OutputKind.PHYSICAL
    assert results[DeviceRole.LEFT_CONTROLLER].output_kind is OutputKind.PHYSICAL
    assert results[DeviceRole.RIGHT_CONTROLLER].output_kind is OutputKind.VIRTUAL
    assert results[DeviceRole.WAIST].output_kind is OutputKind.UNAVAILABLE


def test_observations_validate_pose_data_and_confidence():
    with pytest.raises(ValueError, match="confidence"):
        observation(confidence=1.2)

    with pytest.raises(ValueError, match="quaternion"):
        replace(
            observation(),
            orientation_xyzw=(0.0, 0.0, 0.0, 0.0),
        )
