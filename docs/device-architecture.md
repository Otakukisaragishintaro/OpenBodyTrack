# Hardware-independent VR device architecture

## Product requirement

OpenBodyTrack must support these configurations without changing its tracking core:

1. Camera-only: camera estimates may drive virtual HMD, controllers, and body trackers.
2. Physical HMD only: physical HMD owns the HMD role; cameras may supply virtual controllers and body trackers.
3. Physical HMD plus one controller: the physical devices own their roles; cameras may fill the missing controller and body roles.
4. Physical HMD plus two controllers: physical head and hand pose anchors are retained; cameras add finger articulation and body tracking.
5. Additional physical trackers: each physical tracker owns its assigned logical role while cameras fill unoccupied roles.

## Architectural separation

- Vision providers detect body/hand observations from camera frames.
- Physical-device providers read tracked poses and runtime status from hardware runtimes.
- Observation fusion aligns timestamps and coordinate spaces and estimates confidence.
- Device arbitration assigns exactly one active pose source to each logical role.
- Virtual-device output adapters register only roles that are not already owned by active physical devices.
- Input synthesis (trigger, grip, buttons, locomotion) is separate from pose output. A hand pose alone does not imply controller buttons.

## Current implementation

### Hardware-independent device model

`openbodytrack.devices` defines runtime-independent role names, pose observations,
tracking status, freshness checks, and physical-over-camera arbitration. A camera
observation can be selected as the source for a virtual device only when no preferred,
fresh physical device is tracking that role. Lost, disconnected, low-confidence, or
stale observations cannot create or hold virtual devices.

Logical roles now include HMD, left/right controllers, unassigned controllers,
generic trackers, tracking references, and body roles such as chest, waist, elbows,
knees, and feet.

### SteamVR physical-device provider

`openbodytrack.steamvr` is an optional read-only SteamVR client provider using the
OpenVR API. It does not make SteamVR a required dependency for camera-only users.

Install the optional dependency and run the diagnostic:

```powershell
pip install -e ".[dev,steamvr]"
openbodytrack-steamvr --once
openbodytrack-steamvr --interval 0.1 --hide-serial
```

Start SteamVR and allow its device setup to finish before running the diagnostic.
The provider polls the OpenVR tracked-device table and reports:

- HMD, controller, generic tracker, and tracking-reference device classes.
- Controller left/right role hints; unassigned controllers are not guessed.
- Connected/disconnected state and full, degraded, rotation-only, or lost pose state.
- Position in meters, normalized XYZW orientation, linear/angular velocity when valid.
- Manufacturer, model, serial number, registered device type, and battery data when supplied.

The default tracking origin is SteamVR Standing; Seated can be selected by the provider.
The coordinate-space identifier is explicit (`steamvr_standing_meters` or
`steamvr_seated_meters`). It is not yet aligned with the camera reconstruction world.

A rotation-only fallback is shown in the device snapshot, but it is not emitted as a full
`DeviceObservation`, because a full device pose requires both valid position and orientation.
Only complete, valid poses are returned by `poll_observations()`.

Generic trackers are identified as Generic Trackers. Their anatomical role (waist, chest,
feet, etc.) is not guessed. SteamVR lets users assign tracker roles in its Manage Trackers
settings; a separate role-mapping step is still required before using those devices as
specific body-joint anchors.

### Current limits

The SteamVR provider is a read-only discovery/pose adapter. It does not yet:

- Discover or poll physical devices through OpenXR.
- Register virtual HMDs, controllers, or trackers.
- Synthesize controller trigger, grip, button, joystick, or locomotion input.
- Read/apply SteamVR's generic-tracker anatomical role assignments.
- Align the SteamVR tracking origin with the calibrated camera world.
- Fuse physical and camera poses; the device manager currently arbitrates one source per role.
- Provide GUI device discovery or a calibration wizard.

The Python `openvr` binding is kept behind this adapter. The binding project describes
itself as unofficial and carries a deprecation notice as the ecosystem moves toward OpenXR;
a separate OpenXR provider remains part of the planned architecture.

## Coordinate and timing contract

- Every observation carries a coordinate-space identifier.
- SteamVR Standing/Seated poses are meter-based; camera coordinates are not assumed to be meters.
- Timestamps use one monotonic clock domain for all providers before arbitration.
- Stale samples are rejected; stale physical hardware does not block camera fallback.
- Quaternion orientation is stored as normalized `(x, y, z, w)`.

## Safety against duplicate roles

For each logical role, arbitration returns no more than one selected pose source.
Physical devices win by default. Camera estimates can supply a virtual role only when
physical tracking is absent/unusable. A future runtime adapter must verify that a virtual
device with that role is not already registered before creating it.

## Next implementation steps

1. Validate physical HMD/controller/tracker discovery on Windows with SteamVR running.
2. Add GUI display for discovered hardware and explicit manual tracker-role assignment.
3. Add camera-to-SteamVR coordinate alignment and clock synchronization.
4. Add an OpenXR physical-device provider behind the same observation contract.
5. Add virtual-device lifecycle and controller input synthesis as separate modules.
