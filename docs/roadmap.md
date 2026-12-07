# Roadmap and acceptance criteria

## M0 — Camera and 2D pose MVP (current branch)

Deliver a reproducible Windows setup, camera configuration, independent camera capture, 2D pose overlay, FPS display, and basic tests.

Acceptance:
- Install in a clean Python 3.11 virtual environment.
- Open one camera and display a detected full-body pose.
- Open a second camera in a separate preview without blocking the first capture thread.
- Report missing cameras clearly.
- Run tests without a physical camera or model download.

## M1 — Calibration and 3D reconstruction

- Add ChArUco intrinsics and multi-camera extrinsics calibration.
- Save calibration metadata, image size, camera IDs, and reprojection error.
- Triangulate corresponding 2D joints using calibrated projection matrices.
- Reject low-confidence and geometrically inconsistent observations.
- Validate with a calibration target and reprojection error.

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

Never label image-normalized or model-relative coordinates as calibrated world-space meters. Every stage needs unit tests and a reproducible diagnostic.
