"""Calibrate camera extrinsics from synchronized chessboard image sets.

Expected input layout:
  samples/front/sample_0000.png
  samples/side/sample_0000.png
  samples/front/sample_0001.png
  samples/side/sample_0001.png

The first camera in --cameras is the world-coordinate anchor. Its extrinsics
are identity/zero; every other camera is calibrated relative to that anchor.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import yaml


def _load_intrinsics(path: Path) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    matrix = np.asarray(payload["camera_matrix"], dtype=np.float64)
    distortion = np.asarray(payload["distortion_coefficients"], dtype=np.float64)
    image_size = (int(payload["image_width"]), int(payload["image_height"]))
    return matrix, distortion, image_size


def _find_corners(path: Path, pattern: tuple[int, int]):
    image = cv2.imread(str(path))
    if image is None:
        return None, None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found, corners = cv2.findChessboardCorners(
        gray, pattern, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    if not found:
        return None, None
    refined = cv2.cornerSubPix(
        gray, corners, (11, 11), (-1, -1),
        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 40, 0.0005),
    )
    return refined, (gray.shape[1], gray.shape[0])


def calibrate_rig(
    samples_dir: Path,
    intrinsics_dir: Path,
    camera_ids: list[str],
    columns: int,
    rows: int,
    square_size_m: float,
    output: Path,
) -> dict:
    if len(camera_ids) < 2 or len(set(camera_ids)) != len(camera_ids):
        raise ValueError("Provide at least two unique camera IDs in anchor-first order")
    if columns < 2 or rows < 2 or square_size_m <= 0:
        raise ValueError("Chessboard dimensions and square size must be positive")

    pattern = (columns, rows)
    object_template = np.zeros((rows * columns, 3), dtype=np.float32)
    object_template[:, :2] = np.mgrid[0:columns, 0:rows].T.reshape(-1, 2)
    object_template *= square_size_m

    intrinsics = {}
    for camera_id in camera_ids:
        path = intrinsics_dir / f"{camera_id}.yaml"
        if not path.is_file():
            raise FileNotFoundError(f"Missing intrinsic calibration: {path}")
        matrix, distortion, image_size = _load_intrinsics(path)
        intrinsics[camera_id] = (matrix, distortion, image_size)

    anchor_id = camera_ids[0]
    anchor_matrix, anchor_distortion, anchor_size = intrinsics[anchor_id]
    anchor_folder = samples_dir / anchor_id
    anchor_files = {path.name: path for path in anchor_folder.glob("*.png")}
    if not anchor_files:
        raise RuntimeError(f"No PNG samples found in {anchor_folder}")

    result_cameras = [{
        "id": anchor_id,
        "image_width": anchor_size[0],
        "image_height": anchor_size[1],
        "camera_matrix": anchor_matrix.tolist(),
        "distortion_coefficients": anchor_distortion.reshape(-1).tolist(),
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera": [0.0, 0.0, 0.0],
        "stereo_rms_reprojection_error_px": 0.0,
    }]
    summaries = {anchor_id: {"accepted_pairs": 0, "rms": 0.0}}

    for camera_id in camera_ids[1:]:
        matrix, distortion, image_size = intrinsics[camera_id]
        if image_size != anchor_size:
            raise ValueError(
                f"All cameras must use the same image size for this calibration: "
                f"{anchor_id}={anchor_size}, {camera_id}={image_size}"
            )
        folder = samples_dir / camera_id
        object_points, anchor_points, camera_points = [], [], []
        for name in sorted(anchor_files):
            other_path = folder / name
            if not other_path.is_file():
                continue
            anchor_corners, anchor_found_size = _find_corners(anchor_files[name], pattern)
            camera_corners, camera_found_size = _find_corners(other_path, pattern)
            if anchor_corners is None or camera_corners is None:
                continue
            if anchor_found_size != anchor_size or camera_found_size != image_size:
                raise ValueError(f"Image dimensions changed in calibration sample {name}")
            object_points.append(object_template.copy())
            anchor_points.append(anchor_corners)
            camera_points.append(camera_corners)

        if len(object_points) < 10:
            raise RuntimeError(
                f"{camera_id}: need at least 10 synchronized usable pairs with {anchor_id}; "
                f"found {len(object_points)}"
            )
        rms, _, _, _, _, rotation, translation, _, _ = cv2.stereoCalibrate(
            object_points,
            anchor_points,
            camera_points,
            anchor_matrix.copy(),
            anchor_distortion.copy(),
            matrix.copy(),
            distortion.copy(),
            anchor_size,
            criteria=(
                cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6
            ),
            flags=cv2.CALIB_FIX_INTRINSIC,
        )
        result_cameras.append({
            "id": camera_id,
            "image_width": image_size[0],
            "image_height": image_size[1],
            "camera_matrix": matrix.tolist(),
            "distortion_coefficients": distortion.reshape(-1).tolist(),
            "rotation_world_to_camera": rotation.tolist(),
            "translation_world_to_camera": translation.reshape(-1).tolist(),
            "stereo_rms_reprojection_error_px": float(rms),
        })
        summaries[camera_id] = {
            "accepted_pairs": len(object_points),
            "rms": float(rms),
        }

    payload = {
        "schema_version": 1,
        "coordinate_space": f"{anchor_id}_camera_world",
        "world_unit": "meter",
        "anchor_camera": anchor_id,
        "board_inner_corners": [columns, rows],
        "square_size_m": square_size_m,
        "cameras": result_cameras,
        "calibration_summary": summaries,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--intrinsics", type=Path, default=Path("assets/calibration/intrinsics"))
    parser.add_argument("--cameras", nargs="+", required=True, help="Anchor camera first")
    parser.add_argument("--columns", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--square-size-m", type=float, required=True)
    parser.add_argument(
        "--output", type=Path, default=Path("assets/calibration/multiview.yaml")
    )
    args = parser.parse_args()
    payload = calibrate_rig(
        args.samples, args.intrinsics, args.cameras, args.columns, args.rows,
        args.square_size_m, args.output,
    )
    print(f"Saved multi-camera calibration: {args.output}")
    for camera in payload["calibration_summary"]:
        summary = payload["calibration_summary"][camera]
        print(
            f"  {camera}: pairs={summary['accepted_pairs']} "
            f"RMS={summary['rms']:.4f}px"
        )


if __name__ == "__main__":
    main()
