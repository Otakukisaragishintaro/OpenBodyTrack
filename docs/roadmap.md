# Roadmap and acceptance criteria

## M0 — Camera and 2D pose MVP

- Windows/Python setup, multi-camera capture, 2D pose overlay, FPS.
- Configurable INFO/DEBUG logging and optional rotating log file.
- Camera enumeration with OpenCV backend selection (MSMF/DirectShow).
- Standalone hand-tracking feasibility test for RGB or IR camera feeds.

## M1 — Calibration and 3D reconstruction (in progress)

- Per-camera chessboard intrinsic calibration with saved image size, matrix,
  distortion coefficients, and reprojection error.
- Next: synchronized multi-camera extrinsic calibration and triangulation.
- Reject low-confidence and geometrically inconsistent observations.
- Validate with calibration targets and reprojection error.

## M2 — Stable body motion

- [x] Add backend-independent skeleton definitions and reusable FABRIK primitive.
- [x] Add optional experimental hand pose constraints; retain raw visual landmarks.
- [ ] Validate soft constraints on Windows with camera-distance changes, finger articulation, and two-hand overlap.
- [ ] Add per-joint confidence, missing-joint states, and confidence-weighted pose reconstruction.
- [ ] Add articulated hand kinematics and forward-kinematic generation of unobserved joints.
- [ ] Add hand identity tracking and short-occlusion prediction independently of the IK toggle.
- [ ] Add confidence-aware One Euro/Kalman filtering.
- [ ] Extend the generic skeleton model to branched full-body rigs and multi-camera observation fusion.
- [ ] Add ground-plane estimation, stance detection, and foot locking.

## M3 — Hardware-independent VR device support

- [x] Define logical HMD, controller, body-tracker, generic-tracker, and tracking-reference roles.
- [x] Add fresh-observation checks and physical-device-first role arbitration.
- [x] Permit camera estimates to fill missing physical roles as virtual-device pose sources.
- [x] Implement an optional OpenVR-backed SteamVR physical-device discovery and pose provider.
- [x] Add a CLI diagnostic for connected devices, controller roles, pose validity, and tracking state.
- [ ] Validate on Windows with a running SteamVR runtime and the user's actual HMD/controllers/trackers.
- [ ] Read and map SteamVR generic-tracker anatomical role assignments.
- [ ] Add SteamVR GUI device discovery and manual role assignment.
- [ ] Add OpenXR physical-device discovery and pose provider.
- [ ] Add camera/physical-device coordinate alignment and clock synchronization.
- [ ] Add virtual-device lifecycle management with duplicate-role protection.
- [ ] Add controller input synthesis for trigger, grip, buttons, and locomotion.

## M4 — VRChat integration and performance

- [ ] Add VRChat OSC tracker output with role and coordinate mapping.
- [ ] Add a separately testable SteamVR virtual HMD/controller/tracker output adapter.
- [ ] Validate camera-only desktop/virtual-device workflows.
- [ ] Validate physical HMD only, HMD plus one controller, and HMD plus two controllers.
- [ ] Timestamp capture, inference, reconstruction, filtering, and output.
- [ ] Use bounded latest-frame queues; report latency, FPS, and dropped frames.

## Quality gates

Never label image-normalized or model-relative coordinates as calibrated world-space meters.
Every stage needs unit tests and a reproducible diagnostic. A camera opening successfully does
not prove its stream is RGB or suitable for a given landmark model. A pose observation alone
does not imply controller input. Never register a virtual role while an active physical device
already owns that role.
