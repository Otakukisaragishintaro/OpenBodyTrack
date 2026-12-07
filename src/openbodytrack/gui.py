"""Qt desktop GUI for camera discovery, preview, hand tracking, and diagnostics."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from threading import Thread

import cv2
from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QPushButton, QPlainTextEdit, QSpinBox,
    QVBoxLayout, QWidget,
)

from openbodytrack.capture import BACKENDS, CameraCapture
from openbodytrack.hands import MediaPipeHandsDetector
from openbodytrack.logging_utils import configure_logging

logger = logging.getLogger("openbodytrack.gui")


class _QtLogHandler(logging.Handler):
    def __init__(self, signal: Signal) -> None:
        super().__init__(logging.DEBUG)
        self.signal = signal

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.signal.emit(self.format(record))
        except RuntimeError:
            pass


class _ScanSignals(QObject):
    found = Signal(list)
    failed = Signal(str)


class CameraScanner:
    """Enumerate OpenCV camera indices without blocking the GUI thread."""

    def __init__(self, maximum: int, backend: str) -> None:
        self.signals = _ScanSignals()
        self.maximum = maximum
        self.backend = backend

    def start(self) -> None:
        def run() -> None:
            found = []
            api = BACKENDS[self.backend]
            for index in range(self.maximum + 1):
                cap = cv2.VideoCapture(index, api)
                try:
                    if cap.isOpened():
                        ok, frame = cap.read()
                        if ok and frame is not None:
                            height, width = frame.shape[:2]
                            found.append({
                                "index": index,
                                "backend": cap.getBackendName(),
                                "width": width,
                                "height": height,
                            })
                            logger.info(
                                "camera scan found index=%d backend=%s size=%dx%d",
                                index, cap.getBackendName(), width, height,
                            )
                        else:
                            logger.warning("camera index=%d opened but returned no frame", index)
                except Exception:
                    logger.exception("camera scan failed index=%d", index)
                finally:
                    cap.release()
            self.signals.found.emit(found)
        Thread(target=run, name="camera-scan", daemon=True).start()


class MainWindow(QMainWindow):
    log_line = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("OpenBodyTrack")
        self.resize(1180, 780)
        self.capture: CameraCapture | None = None
        self.hands: MediaPipeHandsDetector | None = None
        self.scanner: CameraScanner | None = None
        self.log_handler = _QtLogHandler(self.log_line)
        self.log_line.connect(self._append_log)
        self.log_handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] %(message)s",
            datefmt="%H:%M:%S",
        ))
        self._build_ui()
        configure_logging("INFO", False)
        logging.getLogger().addHandler(self.log_handler)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_frame)
        self.statusBar().showMessage("就绪")

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        controls = QHBoxLayout()

        self.backend = QComboBox()
        self.backend.addItems(["any", "msmf", "dshow"])
        self.scan_limit = QSpinBox()
        self.scan_limit.setRange(0, 32)
        self.scan_limit.setValue(10)
        self.scan_button = QPushButton("扫描摄像头")
        self.scan_button.clicked.connect(self.scan_cameras)
        self.devices = QComboBox()
        self.devices.setMinimumWidth(260)
        self.refresh_button = QPushButton("打开预览")
        self.refresh_button.clicked.connect(self.start_camera)
        self.stop_button = QPushButton("停止")
        self.stop_button.clicked.connect(self.stop_camera)
        controls.addWidget(QLabel("采集后端"))
        controls.addWidget(self.backend)
        controls.addWidget(QLabel("扫描到"))
        controls.addWidget(self.scan_limit)
        controls.addWidget(self.scan_button)
        controls.addWidget(self.devices, 1)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.stop_button)
        layout.addLayout(controls)

        options = QHBoxLayout()
        self.hand_check = QCheckBox("启用手部追踪")
        self.hand_check.toggled.connect(self.toggle_hands)
        self.file_log_check = QCheckBox("保存详细日志到文件")
        self.file_log_check.toggled.connect(self.configure_logs)
        self.debug_check = QCheckBox("详细调试级别")
        self.debug_check.toggled.connect(self.configure_logs)
        options.addWidget(self.hand_check)
        options.addSpacing(24)
        options.addWidget(self.file_log_check)
        options.addWidget(self.debug_check)
        options.addStretch(1)
        layout.addLayout(options)

        self.preview = QLabel("先扫描并选择摄像头，然后点击“打开预览”")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(640, 420)
        self.preview.setStyleSheet("QLabel { background: #171a20; color: #d7dce2; }")
        layout.addWidget(self.preview, 1)

        self.info = QLabel("摄像头状态：未连接")
        layout.addWidget(self.info)

        log_header = QHBoxLayout()
        log_header.addWidget(QLabel("运行日志"))
        self.clear_logs = QPushButton("清空显示")
        self.clear_logs.clicked.connect(lambda: self.logs.clear())
        log_header.addStretch(1)
        log_header.addWidget(self.clear_logs)
        layout.addLayout(log_header)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(1500)
        self.logs.setMaximumHeight(150)
        layout.addWidget(self.logs)
        self.setCentralWidget(root)

    def _append_log(self, line: str) -> None:
        self.logs.appendPlainText(line)

    def configure_logs(self) -> None:
        level = "DEBUG" if self.debug_check.isChecked() else "INFO"
        enabled = self.file_log_check.isChecked()
        configure_logging(level, enabled, Path("logs"))
        root = logging.getLogger()
        root.addHandler(self.log_handler)
        logger.info("GUI logging changed console_level=%s file_enabled=%s", level, enabled)
        self.statusBar().showMessage(
            f"日志设置已更新：{level}，文件日志{'开启' if enabled else '关闭'}", 4000
        )

    def scan_cameras(self) -> None:
        self.scan_button.setEnabled(False)
        self.devices.clear()
        self.statusBar().showMessage("正在扫描摄像头…")
        self.scanner = CameraScanner(self.scan_limit.value(), self.backend.currentText())
        self.scanner.signals.found.connect(self._scan_finished)
        self.scanner.start()

    def _scan_finished(self, found: list) -> None:
        self.scan_button.setEnabled(True)
        for item in found:
            label = (f"摄像头 {item['index']} — {item['width']}×{item['height']} "
                     f"({item['backend']})")
            self.devices.addItem(label, item["index"])
        if found:
            self.statusBar().showMessage(f"扫描完成：找到 {len(found)} 个可用视频流")
            logger.info("camera scan completed available=%d", len(found))
        else:
            self.statusBar().showMessage("没有找到可读取画面的摄像头")
            logger.warning("camera scan completed no usable cameras")
            QMessageBox.information(
                self, "摄像头扫描", "没有发现可读取画面的设备。请检查 Windows 摄像头隐私权限，"
                "并尝试切换 MSMF / DirectShow 后重新扫描。"
            )

    def start_camera(self) -> None:
        if self.devices.count() == 0:
            QMessageBox.information(self, "尚未选择摄像头", "请先点击“扫描摄像头”。")
            return
        self.stop_camera()
        index = int(self.devices.currentData())
        backend = self.backend.currentText()
        try:
            self.capture = CameraCapture(
                f"camera-{index}", index, 1280, 720, 30, backend
            )
            self.capture.start()
            self.timer.start(15)
            logger.info("GUI preview started index=%d backend=%s", index, backend)
            self.statusBar().showMessage(f"正在预览摄像头 {index}")
        except Exception as exc:
            self.capture = None
            logger.exception("GUI camera startup failed index=%d", index)
            QMessageBox.critical(self, "摄像头打开失败", str(exc))

    def toggle_hands(self, enabled: bool) -> None:
        if enabled:
            try:
                self.hands = MediaPipeHandsDetector()
                logger.info("hand tracking enabled")
            except Exception as exc:
                self.hand_check.blockSignals(True)
                self.hand_check.setChecked(False)
                self.hand_check.blockSignals(False)
                QMessageBox.critical(self, "手部追踪初始化失败", str(exc))
                logger.exception("hand detector initialization failed")
        elif self.hands is not None:
            self.hands.close()
            self.hands = None
            logger.info("hand tracking disabled")

    def _update_frame(self) -> None:
        if self.capture is None:
            return
        packet = self.capture.read_latest()
        if packet is None:
            if self.capture.error:
                self.info.setText(f"摄像头状态：{self.capture.error}")
            return
        frame = packet.image.copy()
        hand_text = "手部追踪：关闭"
        if self.hands is not None:
            try:
                landmarks, handedness, elapsed = self.hands.process(frame)
                self.hands.draw(frame, landmarks)
                hand_text = f"手部：{len(landmarks)} | 推理：{elapsed:.1f} ms"
            except Exception:
                logger.exception("hand tracking frame failed")
                hand_text = "手部追踪：发生错误（详见日志）"
        cv2.putText(frame, hand_text, (14, 30), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (40, 220, 80), 2, cv2.LINE_AA)
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        qimage = QImage(rgb.data, width, height, rgb.strides[0],
                        QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(qimage).scaled(
            self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview.setPixmap(pixmap)
        self.info.setText(
            f"摄像头：{self.capture.camera_id} | 实际后端：{self.capture._capture.getBackendName()} "
            f"| 分辨率：{width}×{height} | {hand_text}"
        )

    def stop_camera(self) -> None:
        self.timer.stop()
        if self.capture is not None:
            self.capture.stop()
            self.capture = None
        self.preview.clear()
        self.preview.setText("摄像头已停止")
        self.info.setText("摄像头状态：未连接")

    def closeEvent(self, event) -> None:
        self.stop_camera()
        if self.hands is not None:
            self.hands.close()
            self.hands = None
        logging.getLogger().removeHandler(self.log_handler)
        event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
