from types import SimpleNamespace

import pytest

from openbodytrack.devices import (
    DeviceRole,
    ObservationSource,
    TrackingStatus,
)
from openbodytrack.steamvr import (
    STEAMVR_COORDINATE_SPACE,
    SteamVRProvider,
)


def _pose(
    *,
    valid=True,
    result=200,
    position=(1.0, 2.0, 3.0),
    rotation=None,
):
    if rotation is None:
        rotation = (
            (1.0, 0.0, 0.0, position[0]),
            (0.0, 1.0, 0.0, position[1]),
            (0.0, 0.0, 1.0, position[2]),
        )
    return SimpleNamespace(
        bPoseIsValid=valid,
        eTrackingResult=result,
        mDeviceToAbsoluteTracking=SimpleNamespace(m=rotation),
        vVelocity=SimpleNamespace(v=(0.1, 0.2, 0.3)),
        vAngularVelocity=SimpleNamespace(v=(0.01, 0.02, 0.03)),
    )


class FakeSystem:
    def __init__(self):
        self.classes = {
            0: 1,  # HMD
            1: 2,  # left controller
            2: 2,  # right controller
            3: 3,  # generic tracker
            4: 4,  # tracking reference
        }
        self.connected = {index: True for index in self.classes}
        self.roles = {1: 1, 2: 2}
        self.poses = [_pose(valid=False) for _ in range(64)]
        for index in self.classes:
            self.poses[index] = _pose()
        self.properties = {
            (0, 1002): "HMD-SERIAL",
            (0, 1005): "ExampleVR",
            (0, 1001): "Example HMD",
            (1, 1002): "LEFT-SERIAL",
            (1, 1001): "Example Controller",
            (2, 1002): "RIGHT-SERIAL",
            (3, 1002): "TRACKER-SERIAL",
            (3, 1001): "Example Tracker",
            (3, 1036): "example/tracker",
        }

    def getDeviceToAbsoluteTrackingPose(self, _origin, _prediction, _buffer):
        return self.poses

    def getTrackedDeviceClass(self, index):
        return self.classes.get(index, 0)

    def isTrackedDeviceConnected(self, index):
        return self.connected.get(index, False)

    def getStringTrackedDeviceProperty(self, index, prop):
        return self.properties.get((index, prop), "")

    def getInt32TrackedDeviceProperty(self, index, prop):
        if prop == 3007:
            return self.roles.get(index, 0)
        raise RuntimeError("unknown integer property")

    def getBoolTrackedDeviceProperty(self, _index, _prop):
        return False

    def getFloatTrackedDeviceProperty(self, _index, _prop):
        return 0.0


class FakeOpenVR:
    VRApplication_Utility = 4
    TrackingUniverseStanding = 1
    TrackingUniverseSeated = 0
    k_unMaxTrackedDeviceCount = 64

    TrackedDeviceClass_Invalid = 0
    TrackedDeviceClass_HMD = 1
    TrackedDeviceClass_Controller = 2
    TrackedDeviceClass_GenericTracker = 3
    TrackedDeviceClass_TrackingReference = 4

    TrackedControllerRole_LeftHand = 1
    TrackedControllerRole_RightHand = 2

    TrackingResult_Running_OK = 200
    TrackingResult_Running_OutOfRange = 201
    TrackingResult_Fallback_RotationOnly = 300

    Prop_ControllerRoleHint_Int32 = 3007
    Prop_SerialNumber_String = 1002
    Prop_ManufacturerName_String = 1005
    Prop_ModelNumber_String = 1001
    Prop_RegisteredDeviceType_String = 1036
    Prop_ControllerType_String = 7000
    Prop_DeviceProvidesBatteryStatus_Bool = 1026
    Prop_DeviceBatteryPercentage_Float = 1012
    Prop_DeviceIsCharging_Bool = 1011

    def __init__(self):
        self.system = FakeSystem()
        self.initialized_as = None
        self.shutdown_called = False

    def isRuntimeInstalled(self):
        return True

    def init(self, application_type):
        self.initialized_as = application_type
        return self.system

    def shutdown(self):
        self.shutdown_called = True


def test_discovers_hmd_both_controller_roles_tracker_and_base_station():
    binding = FakeOpenVR()
    provider = SteamVRProvider(openvr_module=binding)

    provider.connect()
    devices = provider.poll(now=100.0)

    by_index = {device.device_index: device for device in devices}
    assert binding.initialized_as == binding.VRApplication_Utility
    assert by_index[0].role is DeviceRole.HMD
    assert by_index[1].role is DeviceRole.LEFT_CONTROLLER
    assert by_index[2].role is DeviceRole.RIGHT_CONTROLLER
    assert by_index[3].role is DeviceRole.GENERIC_TRACKER
    assert by_index[4].role is DeviceRole.TRACKING_REFERENCE
    assert by_index[0].tracking_status is TrackingStatus.TRACKING
    assert by_index[0].position == (1.0, 2.0, 3.0)
    assert by_index[0].coordinate_space == STEAMVR_COORDINATE_SPACE

    provider.close()
    assert binding.shutdown_called


def test_full_pose_converts_to_shared_physical_observation():
    provider = SteamVRProvider(openvr_module=FakeOpenVR())
    device = provider.poll(now=15.0)[0]

    observation = device.to_observation()

    assert observation is not None
    assert observation.source is ObservationSource.PHYSICAL
    assert observation.role is DeviceRole.HMD
    assert observation.position == (1.0, 2.0, 3.0)
    assert observation.orientation_xyzw == pytest.approx((0.0, 0.0, 0.0, 1.0))


def test_rotation_only_tracking_is_exposed_but_not_misreported_as_full_pose():
    binding = FakeOpenVR()
    binding.system.poses[0] = _pose(valid=True, result=300)
    provider = SteamVRProvider(openvr_module=binding)

    hmd = provider.poll(now=20.0)[0]

    assert hmd.tracking_status is TrackingStatus.DEGRADED
    assert not hmd.position_valid
    assert hmd.orientation_valid
    assert hmd.position is None
    assert hmd.orientation_xyzw == pytest.approx((0.0, 0.0, 0.0, 1.0))
    assert hmd.to_observation() is None


def test_out_of_range_pose_is_available_as_degraded_six_dof_observation():
    binding = FakeOpenVR()
    binding.system.poses[0] = _pose(valid=True, result=201)
    provider = SteamVRProvider(openvr_module=binding)

    hmd = provider.poll(now=21.0)[0]

    assert hmd.tracking_status is TrackingStatus.DEGRADED
    assert hmd.position_valid
    assert hmd.orientation_valid
    assert hmd.to_observation() is not None


def test_disconnected_known_device_remains_visible_in_snapshot():
    binding = FakeOpenVR()
    provider = SteamVRProvider(openvr_module=binding)
    provider.poll(now=1.0)
    binding.system.connected[1] = False

    second = provider.poll(now=2.0)
    left = next(device for device in second if device.device_index == 1)

    assert not left.connected
    assert left.tracking_status is TrackingStatus.DISCONNECTED
    assert left.role is DeviceRole.LEFT_CONTROLLER
    assert left.position is None


def test_unknown_controller_role_is_not_guessed():
    binding = FakeOpenVR()
    binding.system.roles.clear()
    provider = SteamVRProvider(openvr_module=binding)

    left = next(device for device in provider.poll(now=3.0) if device.device_index == 1)

    assert left.role is DeviceRole.UNASSIGNED_CONTROLLER


def test_poll_observations_only_returns_complete_physical_poses():
    binding = FakeOpenVR()
    binding.system.poses[4] = _pose(valid=False)
    provider = SteamVRProvider(openvr_module=binding)

    observations = provider.poll_observations(now=5.0)

    assert len(observations) == 4
    assert all(item.source is ObservationSource.PHYSICAL for item in observations)
    assert all(item.coordinate_space == STEAMVR_COORDINATE_SPACE for item in observations)


def test_provider_uses_injected_system_without_owning_runtime():
    binding = FakeOpenVR()
    provider = SteamVRProvider(openvr_module=binding)
    provider._system = binding.system

    provider.close()

    assert not binding.shutdown_called


def test_rejects_unknown_tracking_origin():
    with pytest.raises(ValueError, match="tracking_origin"):
        SteamVRProvider(openvr_module=FakeOpenVR(), tracking_origin="raw")
