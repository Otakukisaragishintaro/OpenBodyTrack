# OpenBodyTrack

**Windows-first, Chinese-language markerless full-body tracking for VRChat and mixed VR hardware.**

The immediate product goal is webcam-only full-body tracking: detect body landmarks from multiple views, calibrate the cameras into one shared coordinate system, reconstruct a 3D skeleton, and then drive VR trackers. Hand/finger tracking is deliberately postponed until the full-body pipeline is reliable.

## Windows installation

Use 64-bit Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

The existing `openbodytrack` command opens the desktop GUI. The first end-to-end multi-camera FBT preview is currently available through the `openbodytrack-fbt` diagnostic command; its next milestone is integration into the main GUI.

## Full-body tracking: first two-camera test

### 1. Configure the cameras

Copy the example configuration:

```powershell
Copy-Item config/cameras.example.yaml config/cameras.yaml
```

Edit `config/cameras.yaml` and set the correct camera indices, capture backends, and resolutions. Start with two cameras. Mount them firmly so both can see the whole body, with overlapping views from different angles. Keep their capture resolutions identical to the resolutions used during calibration.

### 2. Capture synchronized chessboard samples

Use a rigid, flat chessboard with **9 × 6 inner corners**. The example workflow uses 25 mm squares, entered as 0.025 meters. Keep the printed face visible to every camera.

```powershell
python tools/capture_extrinsics.py --config config/cameras.yaml
```

A window opens for each camera. Show the board to all cameras at the same time, move it through different positions, distances, and tilts, and press **Space** to save a synchronized image set. Capture at least 15–20 good sets; more varied views are better. Press Esc to finish.

The same image sets are used for per-camera intrinsic calibration and for relative camera-position calibration. Avoid blurry images, a bent board, and views where the board is partly outside the image.

### 3. Calibrate each camera's lens

Run once for every camera ID. Example for cameras named `front` and `side`:

```powershell
python tools/calibrate_intrinsics.py --images assets/calibration/extrinsics_samples/front --columns 9 --rows 6 --square-size 0.025 --output assets/calibration/intrinsics/front.yaml
python tools/calibrate_intrinsics.py --images assets/calibration/extrinsics_samples/side --columns 9 --rows 6 --square-size 0.025 --output assets/calibration/intrinsics/side.yaml
```

Use the same physical square size for all cameras. Here, 0.025 means 25 mm expressed in meters.

### 4. Calibrate the shared camera coordinate system

The first camera listed is the world-coordinate anchor:

```powershell
python tools/calibrate_extrinsics.py --samples assets/calibration/extrinsics_samples --intrinsics assets/calibration/intrinsics --cameras front side --columns 9 --rows 6 --square-size-m 0.025 --output assets/calibration/multiview.yaml
```

For three cameras, append the third camera ID, for example `front side rear`. Each non-anchor camera needs at least 10 synchronized usable image pairs with the anchor camera.

### 5. Start the 3D full-body preview

```powershell
openbodytrack-fbt --config config/cameras.yaml --calibration assets/calibration/multiview.yaml
```

The command opens the per-camera 2D pose previews and a separate front/side projection of the reconstructed 3D skeleton. Press Q or Esc to exit.

Useful performance setting:

```powershell
openbodytrack-fbt --model-complexity 0
```

Model complexity 0 is a lighter baseline for checking camera throughput; compare it with 1 after the pipeline works.

## What is implemented in this FBT milestone

- Synchronized multi-camera chessboard sample capture.
- Existing per-camera intrinsic calibration workflow.
- Relative extrinsic calibration for a two-or-more-camera rig, using the first camera as the shared-world anchor.
- Camera model loading with explicit image dimensions, lens distortion, rotation, translation, and world-unit metadata.
- Confidence-weighted multi-view DLT triangulation.
- Reprojection-error rejection for inconsistent camera observations.
- Timestamp-skew rejection so mismatched frames are not fused.
- MediaPipe Pose inference for each camera and a live 3D skeleton preview.

This is a working reconstruction foundation, not yet a finished VRChat tracker driver. The current preview does not yet send tracker data to VRChat or register virtual SteamVR trackers. Those are the next output milestones.

## Development priorities

1. Stabilize two-camera calibration and 3D body reconstruction on the user's Windows setup.
2. Add three-or-more camera fusion, confidence-aware temporal filtering, occlusion handling, and ground/foot constraints.
3. Add VRChat OSC tracker output first, so webcam-only operation can be validated without a physical VR headset.
4. Add optional native SteamVR virtual tracker output.
5. Integrate the complete calibration, tracking, preview, and output workflow into the Chinese GUI.
6. Return to detailed hand/finger tracking only after the full-body system is stable.

## Mixed VR hardware compatibility

The long-term architecture continues to support:

- Webcam-only tracking, with a virtual tracker output path.
- A physical HMD with camera-driven body trackers.
- A physical HMD plus one controller, with cameras filling missing tracking roles where supported.
- A physical HMD plus two controllers, with cameras supplying additional body trackers.
- Physical trackers taking precedence over camera-generated virtual trackers for the same role.

The optional `openbodytrack-steamvr` command only discovers and reads physical SteamVR devices. It does not yet create virtual devices.

## Other developer commands

- `openbodytrack`: Chinese desktop GUI (camera preview, logs, terminal).
- `openbodytrack-cli`: existing multi-camera 2D pose preview.
- `openbodytrack-camera-test`: camera diagnostics.
- `openbodytrack-hands`: separate hand-tracking experiment (not the current priority).
- `openbodytrack-steamvr`: physical SteamVR device discovery.
- `openbodytrack-fbt`: multi-camera 3D full-body tracking preview.

See [docs/roadmap.md](docs/roadmap.md) and [docs/device-architecture.md](docs/device-architecture.md) for architecture and planned work.
