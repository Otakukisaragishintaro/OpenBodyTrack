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

- Lock skeleton topology and segment lengths.
- Add confidence-aware One Euro/Kalman filtering.
- Add joint range constraints, left/right identity checks, and ground-plane estimation.
- Add stance detection and foot locking.
- Test turning, crouching, leg crossing, and brief camera occlusion.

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
