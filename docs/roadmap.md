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

- [x] Add backend-independent skeleton definitions and reusable FABRIK chain solver.
- [x] Add hand IK as an optional post-processing stage; raw MediaPipe landmarks remain available.
- [x] Calibrate finger-bone ratios against current palm width instead of fixed image pixels.
- [x] Replace rigid hand-chain solving with bounded, low-gain soft bone-length corrections.
- [ ] Validate soft constraints on Windows with camera-distance changes, finger articulation, and two-hand overlap.
- [ ] Add confidence-weighted observation fusion and anatomically plausible joint-angle constraints.
- [ ] Add hand identity tracking and short-occlusion prediction independently of the IK toggle.
- [ ] Add confidence-aware One Euro/Kalman filtering.
- [ ] Extend the generic skeleton model to branched full-body rigs and confidence-weighted multi-camera observations.
- [ ] Add ground-plane estimation, stance detection, and foot locking.
- [ ] Test turning, crouching, leg crossing, and brief camera occlusion.

## M3 — Real-time performance

- Timestamp capture, inference, reconstruction, filtering, and output.
- Use bounded latest-frame queues; never allow stale-frame backlog.
- Report per-stage/end-to-end latency, FPS, and dropped frames.
- Benchmark CPU and available acceleration backends at multiple resolutions.

## M4 — VR integration

- Define a versioned world-space skeleton/tracker packet.
- Add UDP output and a separately testable SteamVR/OpenVR bridge.
- Support HMD/controller anchors without substituting them for missing body observations.
- Expose tracking confidence and stale/lost states.

## Quality gates

Never label image-normalized or model-relative coordinates as calibrated world-space meters.
Every stage needs unit tests and a reproducible diagnostic. A camera opening successfully does
not prove its stream is RGB or suitable for a given landmark model.
