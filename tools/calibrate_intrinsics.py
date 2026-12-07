"""Calibrate one camera from chessboard photos and save intrinsics as YAML."""

import argparse
from pathlib import Path

import cv2
import numpy as np
import yaml


def calibrate(image_dir: Path, columns: int, rows: int, square_size: float,
              output: Path) -> float:
    pattern = (columns, rows)
    object_points = np.zeros((rows * columns, 3), np.float32)
    object_points[:, :2] = np.mgrid[0:columns, 0:rows].T.reshape(-1, 2)
    object_points *= square_size
    all_object_points, all_image_points = [], []
    image_size = None
    for path in sorted(image_dir.glob("*")):
        image = cv2.imread(str(path))
        if image is None:
            continue
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        image_size = (gray.shape[1], gray.shape[0])
        found, corners = cv2.findChessboardCorners(
            gray, pattern, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
        if not found:
            continue
        refined = cv2.cornerSubPix(
            gray, corners, (11, 11), (-1, -1),
            (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001))
        all_object_points.append(object_points.copy())
        all_image_points.append(refined)
        print(f"Accepted calibration image: {path.name}")
    if len(all_object_points) < 10 or image_size is None:
        raise RuntimeError(f"Need at least 10 usable chessboard images; found {len(all_object_points)}")
    rms, matrix, distortion, _, _ = cv2.calibrateCamera(
        all_object_points, all_image_points, image_size, None, None)
    payload = {
        "image_width": image_size[0], "image_height": image_size[1],
        "board_inner_corners": [columns, rows], "square_size": square_size,
        "camera_matrix": matrix.tolist(),
        "distortion_coefficients": distortion.reshape(-1).tolist(),
        "rms_reprojection_error_px": float(rms),
        "accepted_images": len(all_object_points),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return float(rms)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--columns", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--square-size", type=float, required=True)
    parser.add_argument("--output", type=Path, default=Path("assets/calibration/intrinsics.yaml"))
    args = parser.parse_args()
    error = calibrate(args.images, args.columns, args.rows, args.square_size, args.output)
    print(f"Calibration saved to {args.output}; RMS reprojection error={error:.4f}px")


if __name__ == "__main__":
    main()
