# OpenBodyTrack

**Open-source multi-camera body tracking for real-time 3D reconstruction and VR.**

The primary user experience is a Windows desktop GUI. It provides camera scanning, live preview, selectable Windows capture backends, optional MediaPipe hand tracking, and configurable detailed logs. The CLI entry point remains available for development diagnostics only.

## Windows desktop app

Use 64-bit Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
openbodytrack
```

The GUI opens with camera discovery and preview controls. Select a capture backend (Auto, Windows Media Foundation, or DirectShow), click **Scan cameras**, choose a discovered stream, then click **Open preview**. Enable **Hand tracking** to overlay MediaPipe hand landmarks and inference time. Enable **Save detailed logs** to write rotating diagnostic logs to `logs/openbodytrack.log`; **Debug level** increases diagnostic verbosity. Logs are also visible in the GUI.

Windows Settings > Privacy & security > Camera must permit desktop-app access. If a camera is not found, switch the backend and scan again. OpenCV camera indices are not stable hardware IDs and cannot reliably identify RGB versus IR sensors.

## Windows Hello / IR camera compatibility

Hello-compatible devices may expose RGB and IR streams separately, but some drivers do not expose the IR sensor to ordinary desktop capture APIs. The GUI reports streams that OpenCV can open and read; it cannot guarantee that a stream is RGB or IR based on its index. Compare the preview images. MediaPipe Hands is primarily intended for visible-light RGB images, so an IR-only stream may be accessible but unsuitable for reliable hand tracking.

## Development CLI

The following entry points remain for automated tests and developer troubleshooting, but are not the normal user workflow:

- `openbodytrack-cli`: multi-camera 2D pose preview from YAML
- `openbodytrack-camera-test`: command-line camera diagnostics
- `openbodytrack-hands`: standalone hand tracking preview

## Intrinsic calibration

Capture at least 10 clear chessboard images from one camera, with the board at varied positions and angles. The default pattern is 9×6 inner corners. Set the square size to the real physical edge length in a consistent unit:

```powershell
python tools/calibrate_intrinsics.py --images .\calibration_photos\front --columns 9 --rows 6 --square-size 25 --output assets/calibration/front_intrinsics.yaml
```

This is single-camera intrinsic calibration only. Multi-camera extrinsic calibration, synchronized 3D triangulation, IK, and SteamVR output remain future work.

See [docs/roadmap.md](docs/roadmap.md).
