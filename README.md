# OpenBodyTrack

Open-source, multi-camera body tracking for real-time 3D pose reconstruction and VR tracker output.

> Early development. The first milestone is a reliable, measurable two-camera MVP—not a claim of production-ready full-body tracking.

## Project goals

- Capture synchronized video from USB cameras and phone streams.
- Estimate 2D body landmarks per camera.
- Calibrate cameras and reconstruct 3D joints from multiple views.
- Stabilize the skeleton with confidence-aware filtering and body constraints.
- Export tracking data to VR applications through a documented bridge.

## Development

The active implementation is being bootstrapped on the `develop/mvp-bootstrap` branch. See its README for Windows setup and the current MVP scope.

## License

License selection is pending. Do not assume this repository grants permission to redistribute third-party model weights.
