"""GUI calibration wizard for multi-camera chessboard rigs."""
from __future__ import annotations

import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import yaml
from PySide6.QtCore import QObject, QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from openbodytrack.capture import CameraCapture

logger = logging.getLogger("openbodytrack.calibration")

BOARD = (9, 6)
SQUARE_SIZE_M = 0.025


class _CalibrationWorker(QObject):
    finished = Signal(str, object)
    failed = Signal(str)

    def __init__(self, config_path: Path, samples: dict[str, list[Path]], output: Path):
        super().__init__()
        self.config_path = config_path
        self.samples = samples
        self.output = output

    def run(self) -> None:
        try:
            result = self._calibrate()
            self.finished.emit("标定完成", result)
        except Exception as exc:
            logger.exception("GUI calibration failed")
            self.failed.emit(str(exc))

    def _calibrate(self) -> dict:
        ids = list(self.samples)
        if len(ids) < 2:
            raise RuntimeError("至少需要两台摄像头")
        object_template = np.zeros((BOARD[0] * BOARD[1], 3), np.float32)
        object_template[:, :2] = np.mgrid[0:BOARD[0], 0:BOARD[1]].T.reshape(-1, 2)
        object_template *= SQUARE_SIZE_M

        intrinsics = {}
        image_sizes = {}
        accepted_by_camera = {}
        for camera_id in ids:
            objects, image_points = [], []
            image_size = None
            for path in self.samples[camera_id]:
                image = cv2.imread(str(path))
                if image is None:
                    continue
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                current_size = (gray.shape[1], gray.shape[0])
                if image_size is not None and current_size != image_size:
                    raise RuntimeError(f"{camera_id}: calibration images have mixed resolutions")
                image_size = current_size
                found, corners = cv2.findChessboardCorners(
                    gray, BOARD, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
                )
                if not found:
                    continue
                refined = cv2.cornerSubPix(
                    gray, corners, (11, 11), (-1, -1),
                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 40, 0.001),
                )
                objects.append(object_template.copy())
                image_points.append(refined)
            if len(objects) < 10 or image_size is None:
                raise RuntimeError(
                    f"{camera_id} 只有 {len(objects)} 组有效棋盘格图像，至少需要 10 组"
                )
            rms, matrix, distortion, _, _ = cv2.calibrateCamera(
                objects, image_points, image_size, None, None
            )
            intrinsics[camera_id] = (matrix, distortion)
            image_sizes[camera_id] = image_size
            accepted_by_camera[camera_id] = {"intrinsic_images": len(objects), "intrinsic_rms_px": float(rms)}

        anchor = ids[0]
        anchor_matrix, anchor_distortion = intrinsics[anchor]
        cameras = [{
            "id": anchor, "image_width": image_sizes[anchor][0],
            "image_height": image_sizes[anchor][1],
            "camera_matrix": anchor_matrix.tolist(),
            "distortion_coefficients": anchor_distortion.reshape(-1).tolist(),
            "rotation_world_to_camera": np.eye(3).tolist(),
            "translation_world_to_camera": [0.0, 0.0, 0.0],
            "stereo_rms_reprojection_error_px": 0.0,
        }]
        summary = {anchor: {**accepted_by_camera[anchor], "stereo_pairs": 0, "stereo_rms_px": 0.0}}

        for camera_id in ids[1:]:
            if image_sizes[camera_id] != image_sizes[anchor]:
                raise RuntimeError("所有摄像头必须使用相同分辨率")
            names = sorted({p.name for p in self.samples[anchor]} &
                           {p.name for p in self.samples[camera_id]})
            object_pairs, points_a, points_b = [], [], []
            for name in names:
                path_a = next(p for p in self.samples[anchor] if p.name == name)
                path_b = next(p for p in self.samples[camera_id] if p.name == name)
                found_a, corners_a = self._corners(path_a)
                found_b, corners_b = self._corners(path_b)
                if found_a and found_b:
                    object_pairs.append(object_template.copy())
                    points_a.append(corners_a)
                    points_b.append(corners_b)
            if len(object_pairs) < 10:
                raise RuntimeError(f"{camera_id} 与 {anchor} 只有 {len(object_pairs)} 组同步有效样本，至少需要 10 组")
            matrix, distortion = intrinsics[camera_id]
            rms, _, _, _, _, rotation, translation, _, _ = cv2.stereoCalibrate(
                object_pairs, points_a, points_b,
                anchor_matrix.copy(), anchor_distortion.copy(),
                matrix.copy(), distortion.copy(), image_sizes[anchor],
                criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6),
                flags=cv2.CALIB_FIX_INTRINSIC,
            )
            cameras.append({
                "id": camera_id, "image_width": image_sizes[camera_id][0],
                "image_height": image_sizes[camera_id][1],
                "camera_matrix": matrix.tolist(),
                "distortion_coefficients": distortion.reshape(-1).tolist(),
                "rotation_world_to_camera": rotation.tolist(),
                "translation_world_to_camera": translation.reshape(-1).tolist(),
                "stereo_rms_reprojection_error_px": float(rms),
            })
            summary[camera_id] = {
                **accepted_by_camera[camera_id], "stereo_pairs": len(object_pairs),
                "stereo_rms_px": float(rms),
            }

        payload = {
            "schema_version": 1, "coordinate_space": f"{anchor}_camera_world",
            "world_unit": "meter", "anchor_camera": anchor,
            "board_inner_corners": list(BOARD), "square_size_m": SQUARE_SIZE_M,
            "cameras": cameras, "calibration_summary": summary,
        }
        self.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.output.with_suffix(".yaml.tmp")
        temporary.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        temporary.replace(self.output)
        return payload

    @staticmethod
    def _corners(path: Path):
        image = cv2.imread(str(path))
        if image is None:
            return False, None
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found, corners = cv2.findChessboardCorners(
            gray, BOARD, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
        )
        if found:
            corners = cv2.cornerSubPix(
                gray, corners, (11, 11), (-1, -1),
                (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 40, 0.001),
            )
        return found, corners


class CalibrationWizard(QWidget):
    """Embedded, guided camera calibration workflow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        executable_dir = Path(sys.executable).resolve().parent
        app_root = next(
            (parent for parent in (executable_dir, *executable_dir.parents)
             if (parent / "pyproject.toml").is_file() and (parent / "config").is_dir()),
            Path.cwd() if not getattr(sys, "frozen", False) else executable_dir,
        )
        self.app_root = app_root
        self.config_path = app_root / "config" / "cameras.yaml"
        if not self.config_path.is_file() and (app_root / "config" / "cameras.example.yaml").is_file():
            self.config_path = app_root / "config" / "cameras.example.yaml"
        self.output_path = app_root / "assets" / "calibration" / "multiview.yaml"
        self.captures: dict[str, CameraCapture] = {}
        self.preview_executor: ThreadPoolExecutor | None = None
        self.camera_items: list[dict] = []
        self.samples: dict[str, list[Path]] = {}
        self.auto_capture_enabled = False
        self._last_auto_capture_at = 0.0
        self._last_sample_signature: np.ndarray | None = None
        self.sample_root = app_root / "assets" / "calibration" / "gui_samples"
        self.worker_thread: QThread | None = None
        self.worker: _CalibrationWorker | None = None
        self.tracking_process = QProcess(self)
        self.tracking_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.tracking_process.readyReadStandardOutput.connect(self._tracking_output)
        self.tracking_process.finished.connect(self._tracking_finished)
        self._build_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_previews)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "多摄像头标定向导 · 使用 9×6 内角点棋盘格，每格 25 mm。"
            "固定摄像头后再标定；标定板需要同时出现在所有摄像头画面中。"
            "所有摄像头应看到同一块标定板的同一面，并尽量保持棋盘格方向一致。"
        ))
        config_row = QHBoxLayout()
        self.config_label = QLabel(f"摄像头配置：{self.config_path}")
        self.config_button = QPushButton("选择配置文件")
        self.config_button.clicked.connect(self._choose_config)
        config_row.addWidget(self.config_label, 1)
        config_row.addWidget(self.config_button)
        layout.addLayout(config_row)

        self.preview_row = QHBoxLayout()
        layout.addLayout(self.preview_row, 1)
        self.status = QLabel("步骤 1：加载摄像头配置并打开预览。")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        controls = QHBoxLayout()
        self.open_button = QPushButton("打开摄像头预览")
        self.open_button.clicked.connect(self.open_cameras)
        self.capture_button = QPushButton("采集同步样本")
        self.capture_button.setEnabled(False)
        self.capture_button.clicked.connect(self.capture_sample)
        self.auto_capture_button = QPushButton("开始自动采集")
        self.auto_capture_button.setEnabled(False)
        self.auto_capture_button.clicked.connect(self.toggle_auto_capture)
        self.auto_target = QSpinBox()
        self.auto_target.setRange(10, 100)
        self.auto_target.setValue(20)
        self.auto_target.setSuffix(" 组目标")
        self.sample_count_label = QLabel("已采集 0 组")
        self.calculate_button = QPushButton("计算并保存标定")
        self.calculate_button.setEnabled(False)
        self.calculate_button.clicked.connect(self.calculate)
        self.stop_button = QPushButton("停止预览")
        self.stop_button.clicked.connect(self.close_cameras)
        self.start_tracking_button = QPushButton("启动全身追踪")
        self.start_tracking_button.setEnabled(self.output_path.is_file())
        self.start_tracking_button.clicked.connect(self.start_tracking)
        self.stop_tracking_button = QPushButton("停止全身追踪")
        self.stop_tracking_button.setEnabled(False)
        self.stop_tracking_button.clicked.connect(self.stop_tracking)
        controls.addWidget(self.open_button)
        controls.addWidget(self.capture_button)
        controls.addWidget(self.auto_capture_button)
        controls.addWidget(self.auto_target)
        controls.addWidget(self.sample_count_label)
        controls.addWidget(self.calculate_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.start_tracking_button)
        controls.addWidget(self.stop_tracking_button)
        layout.addLayout(controls)

        self.result = QLabel("建议采集 15–20 组不同位置、距离和倾斜角度的样本；至少 10 组有效同步样本。")
        self.result.setWordWrap(True)
        layout.addWidget(self.result)

    def _choose_config(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择摄像头配置", str(self.config_path.parent), "YAML (*.yaml *.yml)"
        )
        if filename:
            self.config_path = Path(filename)
            self.config_label.setText(f"摄像头配置：{self.config_path}")

    def open_cameras(self):
        self.close_cameras()
        try:
            config = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            self.camera_items = config.get("cameras", [])
            if len(self.camera_items) < 2:
                raise ValueError("配置文件至少需要两台摄像头")
            self.samples = {str(item["id"]): [] for item in self.camera_items}
            self._last_sample_signature = None
            self._last_auto_capture_at = 0.0
            self.sample_count_label.setText("已采集 0 组")
            self.preview_executor = ThreadPoolExecutor(
                max_workers=min(len(self.camera_items), 4),
                thread_name_prefix="calibration-preview",
            )
            self.calculate_button.setEnabled(False)
            for item in self.camera_items:
                camera_id = str(item["id"])
                cap = CameraCapture(
                    camera_id, item["source"], int(item.get("width", 1280)),
                    int(item.get("height", 720)), int(item.get("fps", 30)),
                    str(item.get("backend", "any")),
                )
                cap.start()
                self.captures[camera_id] = cap
                label = QLabel(f"{camera_id}\n等待画面…")
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setMinimumSize(320, 220)
                label.setStyleSheet("background:#171a20;color:#eee;border:1px solid #444;")
                self.preview_row.addWidget(label)
                item["_preview_label"] = label
            self.timer.start(33)
            self.capture_button.setEnabled(True)
            self.auto_capture_button.setEnabled(True)
            self.status.setText("步骤 2：移动标定板，确保每台摄像头都能清楚看到完整棋盘格。")
        except Exception as exc:  # noqa: BLE001 - surface camera/config failures in the GUI
            self.close_cameras()
            QMessageBox.critical(self, "无法打开摄像头", str(exc))

    @staticmethod
    def _detect_preview_board(frame):
        """Detect the board on a downscaled copy, away from the GUI thread."""
        height, width = frame.shape[:2]
        scale = min(1.0, 640.0 / width)
        if scale < 1.0:
            small = cv2.resize(
                frame, (max(1, int(width * scale)), max(1, int(height * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            small = frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        found, corners = cv2.findChessboardCorners(
            gray, BOARD, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
        )
        if found:
            corners = cv2.cornerSubPix(
                gray, corners, (11, 11), (-1, -1),
                (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 25, 0.01),
            )
            if scale < 1.0:
                corners = corners / scale
        return bool(found), corners

    def _update_previews(self):
        now = perf_counter()
        for item in self.camera_items:
            camera_id = str(item["id"])
            cap = self.captures.get(camera_id)
            if cap is None:
                continue

            future = item.get("_detect_future")
            if future is not None and future.done():
                item.pop("_detect_future", None)
                try:
                    found, corners = future.result()
                    item["_board_found"] = found
                    item["_detected_corners"] = corners
                    item["_detection_timestamp"] = item.pop("_pending_timestamp")
                    item["_last_frame"] = item.pop("_pending_frame")
                    item["_last_timestamp"] = item["_detection_timestamp"]
                except Exception:
                    logger.exception("preview chessboard detection failed camera=%s", camera_id)
                    item["_board_found"] = False

            packet = cap.read_latest()
            if packet is None:
                if cap.error:
                    item["_preview_label"].setText(f"{camera_id}\\n{cap.error}")
                continue

            frame = packet.image
            display = frame.copy()
            detected_at = item.get("_detection_timestamp", 0.0)
            corners = item.get("_detected_corners")
            if corners is not None and now - detected_at < 0.2:
                cv2.drawChessboardCorners(display, BOARD, corners, item.get("_board_found", False))
            state = "已识别棋盘格" if item.get("_board_found") else "未识别棋盘格"
            cv2.putText(
                display, state, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                (40, 220, 80) if item.get("_board_found") else (40, 180, 230),
                2, cv2.LINE_AA,
            )
            rgb = cv2.cvtColor(display, cv2.COLOR_BGR2RGB)
            h, w = rgb.shape[:2]
            qimage = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888).copy()
            pixmap = QPixmap.fromImage(qimage).scaled(
                item["_preview_label"].size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            item["_preview_label"].setPixmap(pixmap)

            # One in-flight detection per camera: never queue stale frames.
            last_submit = item.get("_last_detection_submit", 0.0)
            if (
                self.preview_executor is not None
                and item.get("_detect_future") is None
                and now - last_submit >= 0.15
            ):
                detection_frame = frame.copy()
                item["_pending_frame"] = detection_frame
                item["_pending_timestamp"] = packet.timestamp
                item["_last_detection_submit"] = now
                item["_detect_future"] = self.preview_executor.submit(
                    self._detect_preview_board, detection_frame
                )
        self._auto_capture_tick(now)

    def _sample_readiness(self):
        if not self.camera_items:
            return False, "请先打开摄像头预览。"
        missing = [str(i["id"]) for i in self.camera_items
                   if not i.get("_board_found") or "_last_timestamp" not in i
                   or i.get("_last_frame") is None]
        if missing:
            return False, "等待所有摄像头识别完整棋盘格：" + "、".join(missing)
        timestamps = [float(i["_last_timestamp"]) for i in self.camera_items]
        if perf_counter() - min(timestamps) > 0.5:
            return False, "摄像头画面已过期，正在等待新画面。"
        if max(timestamps) - min(timestamps) > 0.04:
            return False, "摄像头画面时间差超过 40 ms，正在等待同步画面。"
        return True, "同步画面合格。"

    def _current_pose_signature(self):
        values = []
        for item in self.camera_items:
            corners = item.get("_detected_corners")
            frame = item.get("_last_frame")
            if corners is None or frame is None:
                return None
            height, width = frame.shape[:2]
            normalized = np.asarray(corners, dtype=np.float32).reshape(-1, 2).copy()
            normalized[:, 0] /= max(width, 1)
            normalized[:, 1] /= max(height, 1)
            values.append(normalized.reshape(-1))
        return np.concatenate(values) if values else None

    def _auto_capture_tick(self, now: float):
        if not self.auto_capture_enabled:
            return
        count = len(next(iter(self.samples.values()), []))
        target = self.auto_target.value()
        if count >= target:
            self._set_auto_capture(False)
            self.status.setText(f"自动采集完成：已采集 {count}/{target} 组。可以计算并保存标定。")
            return
        ready, reason = self._sample_readiness()
        if not ready:
            self.status.setText(f"自动采集中（{count}/{target}）：{reason}")
            return
        if now - self._last_auto_capture_at < 1.0:
            return
        signature = self._current_pose_signature()
        if signature is None:
            return
        if self._last_sample_signature is not None:
            if signature.shape != self._last_sample_signature.shape:
                self._last_sample_signature = None
            else:
                movement = float(np.sqrt(np.mean((signature - self._last_sample_signature) ** 2)))
                if movement < 0.012:
                    self.status.setText(
                        f"自动采集中（{count}/{target}）：姿态变化较小，请移动或倾斜标定板。"
                    )
                    return
        self.capture_sample(automatic=True)

    def toggle_auto_capture(self):
        if self.auto_capture_enabled:
            self._set_auto_capture(False)
            self.status.setText("已暂停自动采集；可以继续手动采集。")
            return
        if not self.camera_items:
            self.status.setText("请先打开摄像头预览，再开始自动采集。")
            return
        count = len(next(iter(self.samples.values()), []))
        if count >= self.auto_target.value():
            self.status.setText("当前样本数已达到目标；请提高目标组数或重新打开预览。")
            return
        self._set_auto_capture(True)
        self.status.setText("自动采集已启动：请缓慢改变标定板的位置、距离和倾斜角度。")

    def _set_auto_capture(self, enabled: bool):
        self.auto_capture_enabled = enabled
        self.auto_capture_button.setText("停止自动采集" if enabled else "开始自动采集")
        self.auto_target.setEnabled(not enabled)

    def capture_sample(self, automatic: bool = False):
        ready, reason = self._sample_readiness()
        if not ready:
            if not automatic:
                self.status.setText("暂不能采集：" + reason)
            return False
        signature = self._current_pose_signature()
        sample_id = len(next(iter(self.samples.values())))
        stem = f"sample_{sample_id:04d}.png"
        saved_paths = {}
        for item in self.camera_items:
            camera_id = str(item["id"])
            folder = self.sample_root / camera_id
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / stem
            if not cv2.imwrite(str(path), item["_last_frame"]):
                self.status.setText(f"保存失败：{path}")
                return
            saved_paths[camera_id] = path
        for camera_id, path in saved_paths.items():
            self.samples[camera_id].append(path)
        count = sample_id + 1
        self._last_sample_signature = signature
        self.sample_count_label.setText(f"已采集 {count} 组")
        self.calculate_button.setEnabled(count >= 10)
        if automatic:
            self._last_auto_capture_at = perf_counter()
            self.status.setText(
                f"自动采集成功：{count}/{self.auto_target.value()} 组。请继续缓慢改变标定板姿态。"
            )
        else:
            self._last_auto_capture_at = perf_counter()
            self.status.setText(
                f"已采集 {count} 组同步样本。请继续改变标定板在画面中的位置、距离和倾斜角度。"
            )
        return True

    def calculate(self):
        if self.worker_thread is not None:
            return
        self.close_cameras()
        self.calculate_button.setEnabled(False)
        self.capture_button.setEnabled(False)
        self.status.setText("正在计算内参和摄像头之间的空间关系，请稍候…")
        self.worker_thread = QThread(self)
        self.worker = _CalibrationWorker(self.config_path, self.samples, self.output_path)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.finished.connect(self._calibration_finished)
        self.worker.failed.connect(self._calibration_failed)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.failed.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self._cleanup_worker)
        self.worker_thread.start()

    def _calibration_finished(self, message: str, payload: dict):
        summary = payload["calibration_summary"]
        lines = [
            f"{key}: 内参 {value['intrinsic_images']} 组 / RMS "
            f"{value['intrinsic_rms_px']:.3f}px；外参 {value['stereo_pairs']} 组 / "
            f"RMS {value['stereo_rms_px']:.3f}px"
            for key, value in summary.items()
        ]
        high_error = any(
            value["intrinsic_rms_px"] > 1.5 or value["stereo_rms_px"] > 1.5
            for value in summary.values()
        )
        self.status.setText(
            "标定已保存，但误差偏高，建议检查样本后重新采集。"
            if high_error else message + "。标定文件已保存。"
        )
        self.start_tracking_button.setEnabled(True)
        self.result.setText("标定质量报告（1.5 px 为提示阈值，并非绝对标准）：\n" +
                            "\n".join(lines) + f"\n文件：{self.output_path}")
        if high_error:
            QMessageBox.warning(
                self, "标定完成，但建议检查质量",
                "标定结果已保存，但至少一台摄像头的重投影误差超过 1.5 px。"
                "建议检查棋盘格是否平整、图像是否模糊、样本角度是否充分，再决定是否重新标定。",
            )
        else:
            QMessageBox.information(
                self, "标定完成", "多摄像头标定已保存。建议进入三维预览验证。"
            )

    def _calibration_failed(self, message: str):
        self.status.setText("标定失败：" + message)
        self.calculate_button.setEnabled(True)
        QMessageBox.critical(self, "标定失败", message)

    def _cleanup_worker(self):
        self.worker = None
        self.worker_thread = None

    def start_tracking(self):
        if self.tracking_process.state() != QProcess.ProcessState.NotRunning:
            return
        config_path = self.config_path.resolve()
        calibration_path = self.output_path.resolve()
        if not config_path.is_file() or not calibration_path.is_file():
            QMessageBox.warning(self, "缺少配置", "请先选择有效的摄像头配置并完成标定。")
            return
        if getattr(sys, "frozen", False):
            program = sys.executable
            arguments = ["--fbt", "--config", str(config_path),
                         "--calibration", str(calibration_path)]
        else:
            program = sys.executable
            arguments = ["-m", "openbodytrack.fbt_app", "--config", str(config_path),
                         "--calibration", str(calibration_path)]
        self.tracking_process.setWorkingDirectory(str(self.app_root))
        self.tracking_process.start(program, arguments)
        self.start_tracking_button.setEnabled(False)
        self.stop_tracking_button.setEnabled(True)
        self.status.setText("正在启动多摄像头全身追踪预览…")

    def _tracking_output(self):
        output = bytes(self.tracking_process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if output.strip():
            self.status.setText(output.strip().splitlines()[-1][-240:])

    def _tracking_finished(self, exit_code: int, _status):
        self.start_tracking_button.setEnabled(self.output_path.is_file())
        self.stop_tracking_button.setEnabled(False)
        self.status.setText(f"全身追踪预览已退出（代码 {exit_code}）")

    def stop_tracking(self):
        if self.tracking_process.state() != QProcess.ProcessState.NotRunning:
            self.tracking_process.terminate()
            if not self.tracking_process.waitForFinished(2000):
                self.tracking_process.kill()
        self.start_tracking_button.setEnabled(self.output_path.is_file())
        self.stop_tracking_button.setEnabled(False)

    def close_cameras(self):
        self.timer.stop()
        self._set_auto_capture(False)
        self.auto_capture_button.setEnabled(False)
        if self.preview_executor is not None:
            self.preview_executor.shutdown(wait=False, cancel_futures=True)
            self.preview_executor = None
        for cap in self.captures.values():
            cap.stop()
        self.captures.clear()
        for item in self.camera_items:
            label = item.get("_preview_label")
            if label is not None:
                self.preview_row.removeWidget(label)
                label.deleteLater()
        self.camera_items = []
        self.capture_button.setEnabled(False)

    def closeEvent(self, event):
        self.close_cameras()
        self.stop_tracking()
        if self.worker_thread is not None:
            self.worker_thread.quit()
            self.worker_thread.wait(3000)
        super().closeEvent(event)
