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

`openbodytrack.devices` defines runtime-independent role names, pose observations,
tracking status, freshness checks, and physical-over-camera arbitration. A camera
observation can be selected as the source for a virtual device only when no preferred,
fresh physical device is tracking that role. Lost, disconnected, low-confidence, or
stale observations cannot create or hold virtual devices.

This module is a policy/data layer only. SteamVR/OpenVR and OpenXR discovery, device
registration, controller input mapping, clock synchronization, and coordinate calibration
are separate future adapters. The current code does not yet create actual virtual devices.

## Coordinate and timing contract

- Every observation carries a coordinate-space identifier.
- Positions are not assumed to be meters unless an upstream calibration guarantees it.
- Timestamps use one monotonic clock domain for all providers before arbitration.
- Stale samples are rejected; stale physical hardware does not block camera fallback.
- Quaternion orientation is stored as normalized `(x, y, z, w)`.

## Safety against duplicate roles

For each logical role, arbitration returns no more than one selected pose source.
Physical devices win by default. Camera estimates can supply a virtual role only when
physical tracking is absent/unusable. A later runtime adapter must also verify that a
virtual device with that role is not already registered before creating it.

## Not implemented yet

- SteamVR/OpenVR and OpenXR provider adapters.
- Actual virtual HMD/controller/tracker registration.
- Trigger, grip, button, joystick, and locomotion input synthesis.
- Camera/physical-device spatial alignment and multi-source fusion.
- GUI hardware discovery, manual role assignment, and calibration wizard.
