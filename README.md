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

The desktop GUI includes a **摄像头标定** tab. A portable Windows GUI launcher is produced by the Windows Desktop EXE workflow. Download the `OpenBodyTrack-Windows-x64` artifact and extract it to `dist/OpenBodyTrack/` inside your existing Git checkout, then double-click `dist/OpenBodyTrack/OpenBodyTrack.exe`. It reads `config/cameras.yaml` and writes calibration data under the repository's `assets/` directory by locating the checkout root. The EXE does not contain or replace the Git repository, source code, camera configuration, or calibration data. Continue using Git normally from the project root; `dist/` is ignored by Git. Python is not required to launch the packaged GUI.

The EXE is only a packaged GUI launcher with the dependencies needed to run the desktop interface and calibration workflow; it is not a replacement for the source checkout. VRChat OSC and native SteamVR tracker output are still separate development milestones; the EXE does not imply those features are complete.

## Full-body tracking: first two-camera test

### 1. Configure the cameras

Copy the example configuration:

```powershell
Copy-Item config/cameras.example.yaml config/cameras.yaml
```

Edit `config/cameras.yaml` and set the correct camera indices, capture backends, and resolutions. Start with two cameras. Mount them firmly so both can see the whole body, with overlapping views from different angles. Keep their capture resolutions identical to the resolutions used during calibration.

### 2. Complete calibration in the GUI

Open the **摄像头标定** tab and select `config/cameras.yaml` (or start from the included `config/cameras.example.yaml`). Click **打开摄像头预览**. The GUI shows every camera and whether it can detect the complete 9 × 6 inner-corner chessboard.

Move the same rigid board through varied positions, distances, and tilts while keeping its printed face consistently oriented toward all cameras. You can click **采集同步样本** to save a set manually, or use **开始自动采集** (default target: 20 sets). Automatic mode saves only when every camera detects the board, frame timestamps are within 40 ms, and the board pose has changed sufficiently from the previous saved sample. It waits at least one second between sets, stops at the target, and can be paused at any time. Keep moving and tilting the board slowly; automatic capture does not move the board for you. Collect at least 15–20 varied sets; at least 10 valid synchronized pairs are required for each camera pair.

Click **计算并保存标定**. The GUI calculates each camera's intrinsics and the rig extrinsics in a background worker, displays reprojection-error summaries, and saves `assets/calibration/multiview.yaml`. The prior calibration file is replaced only after a new calibration calculation succeeds. After calibration, click **启动全身追踪** in the same tab to launch the current 2D-to-3D reconstruction preview without entering a terminal command. The preview is currently shown in separate OpenCV windows; an embedded Qt tracking viewport and VRChat output remain future work.

The included chessboard has **9 × 6 inner corners**, with 25 mm squares. Print at 100% scale and verify a square measures 25 mm. Use a rigid flat backing; do not use a curled sheet.

### 5. Start the 3D full-body preview

Use the **启动全身追踪** button in the GUI's 摄像头标定 tab. The current preview opens per-camera 2D pose windows and a separate front/side projection of the reconstructed 3D skeleton. Press Q or Esc in a preview window to exit. The source-only CLI remains available for developer diagnostics.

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
5. Integrate the complete live tracking, preview, and output workflow into the Chinese GUI.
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

- `openbodytrack`: Chinese desktop GUI (camera preview, calibration wizard, logs; developer terminal only in source mode).
- `openbodytrack-cli`: existing multi-camera 2D pose preview.
- `openbodytrack-camera-test`: camera diagnostics.
- `openbodytrack-hands`: separate hand-tracking experiment (not the current priority).
- `openbodytrack-steamvr`: physical SteamVR device discovery.
- `openbodytrack-fbt`: multi-camera 3D full-body tracking preview.

See [docs/roadmap.md](docs/roadmap.md) and [docs/device-architecture.md](docs/device-architecture.md) for architecture and planned work.


For the portable Windows build, extract the `OpenBodyTrack-Windows-x64` artifact into this repository's `dist/OpenBodyTrack` folder. Launch `OpenBodyTrack.exe` directly; source files, Git metadata, camera configuration, calibration samples, calibration output, and logs remain in the repository workspace and are not embedded into or overwritten by the launcher.
