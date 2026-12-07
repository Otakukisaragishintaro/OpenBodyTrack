# OpenBodyTrack

**Open-source multi-camera body tracking for real-time 3D reconstruction and VR.**

This branch contains the initial Windows-friendly Python MVP foundation. It opens configured cameras, runs MediaPipe Pose per camera, overlays landmarks, and reports per-camera FPS. Multi-view calibration, triangulation, temporal fusion, IK, and VR output are staged next; they are not yet implemented.

## Status

- [x] Repository and Python package bootstrap
- [x] Configurable camera capture (USB index or OpenCV stream URL)
- [x] Per-camera 2D pose detection and preview
- [x] FPS and camera error diagnostics
- [x] Basic automated tests and CI
- [ ] Camera intrinsics/extrinsics calibration
- [ ] Confidence-aware multi-view triangulation
- [ ] Skeleton constraints, filtering, and foot locking
- [ ] UDP / SteamVR tracker bridge

## Windows quick start

Use 64-bit Python 3.11 for the initial dependency set.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item config\cameras.example.yaml config\cameras.yaml
openbodytrack --config config/cameras.yaml
```

Press **Q** or **Esc** in the preview window to quit.

## Camera configuration

Edit `config/cameras.yaml`. A numeric source selects a local camera index; a quoted URL selects an OpenCV-compatible network stream.

```yaml
cameras:
  - id: front
    source: 0
    width: 1280
    height: 720
    fps: 30
  # - id: side
  #   source: 1
  #   width: 1280
  #   height: 720
  #   fps: 30
```

Start with one camera to verify drivers and framing, then enable the second. Cameras need overlapping views and calibration before 3D reconstruction is possible.

## Current MVP behavior

- MediaPipe Pose landmarks in normalized image coordinates.
- Independent pose overlay for each camera.
- Per-camera processing FPS and camera read error reporting.
- Separate capture thread per camera with a latest-frame slot to avoid stale-frame backlogs.

This is a 2D diagnostic preview, not a calibrated 3D tracker. Do not use these landmarks as VR tracker poses yet.

## Layout

```text
src/openbodytrack/
  app.py             CLI and preview loop
  capture.py         threaded OpenCV camera input
  pose.py            MediaPipe Pose adapter
  skeleton.py        landmark data model
  diagnostics.py     FPS measurement
config/
tests/
docs/
```

## Design principles

1. Keep capture, inference, reconstruction, filtering, IK, and VR transport modular.
2. Carry confidence and timestamps with every landmark.
3. Never label image-normalized or model-relative coordinates as calibrated world-space coordinates.
4. Measure latency and queue age; discard stale frames instead of accumulating backlog.
5. Track third-party model and dependency licenses explicitly.

See [docs/roadmap.md](docs/roadmap.md) for milestones and acceptance criteria.
