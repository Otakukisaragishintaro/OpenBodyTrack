# Roadmap and acceptance criteria

## Priority 1 — Markerless full-body tracking (current focus)

### FBT-1: Calibrated multi-camera 3D reconstruction

- [x] Reuse per-camera chessboard intrinsic calibration.
- [x] Capture synchronized calibration-board samples across all configured cameras.
- [x] Calibrate each camera's extrinsics relative to an anchor camera.
- [x] Define calibrated camera models with explicit world coordinate space and units.
- [x] Add confidence-weighted multi-view DLT triangulation.
- [x] Reject unsynchronized observations and high-reprojection-error outliers.
- [x] Add a multi-camera MediaPipe Pose runtime and live 3D skeleton preview.
- [ ] Validate calibration and reconstructed joint stability on Windows with the user's cameras.
- [ ] Integrate calibration capture and FBT preview into the main Chinese GUI.

### FBT-2: Stable full-body reconstruction

- [ ] Add robust same-person association across camera views (initially one primary person).
- [ ] Add per-joint confidence, explicit missing-joint state, and confidence-weighted temporal filtering.
- [ ] Add short-occlusion prediction without inventing high-confidence observations.
- [ ] Add body-segment constraints as soft priors, not hard fixed-length IK that overrides reliable vision.
- [ ] Add floor-plane estimation, foot contact, stance detection, and foot locking.
- [ ] Add timestamped latency/FPS/drop-frame telemetry and bounded latest-frame scheduling.
- [ ] Validate three-or-more camera reconstruction and partial camera failure behavior.

### FBT-3: VR output

- [ ] Add VRChat OSC tracker output with configurable tracker roles and coordinate mapping.
- [ ] Validate webcam-only VRChat operation without requiring a physical HMD.
- [ ] Add a separately testable native SteamVR virtual-tracker output adapter.
- [ ] Add output calibration/reset, tracker enable/disable, and duplicate-role protection.
- [ ] Validate physical HMD only, HMD + one controller, and HMD + two controllers.
- [ ] Add camera/physical-device coordinate alignment and clock synchronization.

## Priority 2 — Desktop product workflow

- [ ] Integrate multi-camera selection, calibration wizard, camera preview, 3D skeleton preview, and output settings into the Chinese GUI.
- [ ] Provide calibration quality indicators: accepted image pairs, intrinsic RMS, stereo RMS, and per-joint reprojection error.
- [ ] Persist camera configuration, calibration profiles, output settings, and performance preferences.
- [ ] Provide reproducible diagnostic export and log capture.

## Priority 3 — Hands and advanced IK (postponed)

- [x] Keep experimental hand IK isolated behind an independent toggle.
- [ ] Revisit hand tracking only after FBT is stable.
- [ ] Add hand identity tracking and confidence-aware short-occlusion prediction.
- [ ] Use articulated hand constraints as soft priors and preserve raw vision observations.

## Existing foundation

- [x] Windows camera capture with MSMF/DirectShow selection and latest-frame buffering.
- [x] Chinese-first Qt desktop GUI, embedded terminal, and separate run logs.
- [x] MediaPipe Pose and Hands adapters.
- [x] Optional experimental hand IK, isolated from raw vision landmarks.
- [x] Hardware-independent logical HMD/controller/body-tracker roles.
- [x] Optional OpenVR-backed physical SteamVR device discovery and pose diagnostic.

## Quality gates

Never label image-normalized or model-relative coordinates as calibrated world-space meters.
The calibration board's physical square size defines the reconstructed world unit. Every
triangulated joint must retain confidence, contributing camera IDs, and reprojection error.
Reject unsynchronized camera samples rather than fusing them. Body constraints must remain
soft priors and must never force visibly incorrect joints into a rigid pose. A 3D preview is
not proof of VRChat output; tracker transport needs its own end-to-end validation.
