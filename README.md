# OpenBodyTrack

**Open-source multi-camera body tracking for real-time 3D reconstruction and VR.**

This branch adds configurable diagnostics, camera backend probing, a MediaPipe Hands feasibility app, and the first single-camera chessboard intrinsics calibration tool. Multi-camera extrinsics, 3D triangulation, IK, and VR output are still future work.

## Windows setup

Use 64-bit Python 3.11. The dependency set installs the OpenCV contrib distribution used by the MediaPipe stack; avoid manually installing multiple OpenCV wheel variants into the same environment.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item config\cameras.example.yaml config\cameras.yaml
```

## Camera compatibility testing

Scan camera indices with the default OpenCV backend:

```powershell
openbodytrack-camera-test --max-index 10 --backend any --log-file
```

If a device is missing, repeat with Windows Media Foundation and DirectShow:

```powershell
openbodytrack-camera-test --max-index 10 --backend msmf --log-file
openbodytrack-camera-test --max-index 10 --backend dshow --log-file
```

The diagnostic reports whether a device opens, which backend actually opened it, frame dimensions, and basic luminance statistics. OpenCV indices are not stable hardware IDs and do not reliably label RGB versus infrared sensors. Windows Settings > Privacy & security > Camera must permit desktop-app access. Some Windows Hello devices expose separate RGB and IR streams, and some drivers restrict simultaneous access.

## Hand-tracking feasibility test

Select the camera index reported by the scan:

```powershell
openbodytrack-hands --source 0 --backend msmf --log-file --log-level DEBUG
```

Try `--backend dshow` if Media Foundation fails. The preview shows detected hand landmarks and inference time. Press Q or Esc to quit. The log file is `logs/openbodytrack.log`.

**Windows Hello note:** Hello-compatible cameras commonly include an IR sensor, but the presence of an IR sensor does not guarantee that it is exposed as a normal OpenCV camera. MediaPipe Hands is primarily intended for ordinary visible-light images. If the selected stream is monochrome IR, the test may open successfully yet fail to detect hands. That is a useful compatibility result, not a successful tracking result. Prefer the RGB stream for the initial hand test.

## Full-body 2D preview

```powershell
openbodytrack --config config/cameras.yaml --log-file --log-level DEBUG
```

Use numeric camera indices or quoted OpenCV-compatible stream URLs. Per-camera `backend` may be `any`, `msmf`, or `dshow`.

## Optional detailed logging

Logging is enabled at INFO on the console by default. Add `--log-file` to enable a rotating DEBUG log at `logs/openbodytrack.log` (5 MB per file, five backups). Use `--log-level DEBUG` for detailed console diagnostics. Without `--log-file`, no log file is created.

## Intrinsic calibration

Capture at least 10 clear chessboard images from one camera, with the board at varied positions and angles. The default pattern is 9×6 inner corners. Set the square size to the real physical edge length in a consistent unit:

```powershell
python tools/calibrate_intrinsics.py --images .\calibration_photos\front --columns 9 --rows 6 --square-size 25 --output assets/calibration/front_intrinsics.yaml
```

The output contains image dimensions, camera matrix, distortion coefficients, accepted image count, and RMS reprojection error. The square size is assumed to be in millimeters in this example. Use the same image resolution during subsequent tracking or recalibrate.

## Current limitations

- Intrinsic calibration is implemented for one camera at a time.
- Multi-camera extrinsic calibration and synchronized 3D triangulation are not implemented yet.
- 2D model landmarks are not world-space coordinates.
- No SteamVR tracker output exists yet.

See [docs/roadmap.md](docs/roadmap.md).
