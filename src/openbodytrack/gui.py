"""Chinese-first Qt desktop GUI with an embedded system terminal and log viewer."""

from __future__ import annotations

import locale
import logging
import os
import sys
from pathlib import Path
from threading import Thread

import cv2
from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from openbodytrack.capture import BACKENDS, CameraCapture
from openbodytrack.calibration_wizard import CalibrationWizard
from openbodytrack.hand_ik import HandIKSolver
from openbodytrack.hands import MediaPipeHandsDetector
from openbodytrack.logging_utils import configure_logging

logger = logging.getLogger("openbodytrack.gui")

HAND_EDGES = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
)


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
                                "摄像头扫描发现设备 index=%d backend=%s size=%dx%d",
                                index, cap.getBackendName(), width, height,
                            )
                        else:
                            logger.warning("摄像头 index=%d 已打开但没有返回画面", index)
                except Exception:
                    logger.exception("扫描摄像头 index=%d 时发生异常", index)
                finally:
                    cap.release()
            self.signals.found.emit(found)
        Thread(target=run, name="camera-scan", daemon=True).start()


class MainWindow(QMainWindow):
    log_line = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("OpenBodyTrack 多摄像头动捕")
        self.resize(1280, 860)
        self.capture: CameraCapture | None = None
        self.hands: MediaPipeHandsDetector | None = None
        self.hand_ik = HandIKSolver(calibration_frames=20)
        self.scanner: CameraScanner | None = None
        self.terminal = QProcess(self)
        self.terminal.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.terminal.readyReadStandardOutput.connect(self._read_terminal_stdout)
        self.terminal.readyReadStandardError.connect(self._read_terminal_stderr)
        self.terminal.started.connect(self._terminal_started)
        self.terminal.finished.connect(self._terminal_finished)
        self.terminal.errorOccurred.connect(self._terminal_error)

        self.log_handler = _QtLogHandler(self.log_line)
        self.log_line.connect(self._append_log)
        self.log_handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        self._build_ui()
        configure_logging("INFO", False)
        logging.getLogger().addHandler(self.log_handler)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_frame)
        self.statusBar().showMessage("就绪")
        if not getattr(sys, "frozen", False):
            self._start_terminal()

    def _build_ui(self) -> None:
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_main_page(), "主界面")
        self.calibration_wizard = CalibrationWizard(self)
        self.tabs.addTab(self.calibration_wizard, "摄像头标定")
        if not getattr(sys, "frozen", False):
            self.tabs.addTab(self._build_terminal_page(), "开发者终端")
        self.tabs.addTab(self._build_log_page(), "运行日志")
        self.setCentralWidget(self.tabs)

    def _build_main_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        controls = QHBoxLayout()
        self.backend = QComboBox()
        self.backend.addItem("自动选择（推荐）", "any")
        self.backend.addItem("Windows Media Foundation", "msmf")
        self.backend.addItem("DirectShow", "dshow")
        self.scan_limit = QSpinBox()
        self.scan_limit.setRange(0, 32)
        self.scan_limit.setValue(10)
        self.scan_button = QPushButton("扫描摄像头")
        self.scan_button.clicked.connect(self.scan_cameras)
        self.devices = QComboBox()
        self.devices.setMinimumWidth(300)
        self.open_button = QPushButton("打开预览")
        self.open_button.clicked.connect(self.start_camera)
        self.stop_button = QPushButton("停止摄像头")
        self.stop_button.clicked.connect(self.stop_camera)
        controls.addWidget(QLabel("采集方式："))
        controls.addWidget(self.backend)
        controls.addWidget(QLabel("扫描编号上限："))
        controls.addWidget(self.scan_limit)
        controls.addWidget(self.scan_button)
        controls.addWidget(self.devices, 1)
        controls.addWidget(self.open_button)
        controls.addWidget(self.stop_button)
        layout.addLayout(controls)

        options = QHBoxLayout()
        self.hand_check = QCheckBox("启用手部追踪")
        self.hand_check.toggled.connect(self.toggle_hands)
        self.ik_check = QCheckBox("启用手部 IK（实验）")
        self.ik_check.setToolTip(
            "使用 MediaPipe 局部 3D 关键点和掌宽归一化骨长约束。"
            "首次需要约 20 个有效帧校准；关闭后完全绕过 IK。"
        )
        self.ik_check.toggled.connect(self.toggle_ik)
        self.file_log_check = QCheckBox("保存详细日志到文件")
        self.file_log_check.toggled.connect(self.configure_logs)
        self.debug_check = QCheckBox("启用 DEBUG 调试信息")
        self.debug_check.toggled.connect(self.configure_logs)
        options.addWidget(self.hand_check)
        options.addWidget(self.ik_check)
        options.addSpacing(24)
        options.addWidget(self.file_log_check)
        options.addWidget(self.debug_check)
        options.addStretch(1)
        layout.addLayout(options)

        self.preview = QLabel("请先扫描摄像头，选择设备后点击“打开预览”")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(640, 460)
        self.preview.setStyleSheet(
            "QLabel { background: #171a20; color: #d7dce2; border: 1px solid #3a414b; }"
        )
        layout.addWidget(self.preview, 1)

        self.info = QLabel("摄像头状态：未连接")
        layout.addWidget(self.info)
        hint = QLabel("提示：Windows Hello 的 RGB / 红外画面需要通过预览实际辨别；"
                      "红外流可打开不代表一定适用于 MediaPipe 手部识别。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8b929c;")
        layout.addWidget(hint)
        return page

    def _build_terminal_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        description = QLabel(
            "内置系统命令行。Windows 下使用 cmd.exe，可运行常规诊断命令、"
            "查看环境和排查设备问题。此终端执行的是系统命令，请确认输入内容后再运行。"
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.terminal_output = QPlainTextEdit()
        self.terminal_output.setReadOnly(True)
        self.terminal_output.setMaximumBlockCount(5000)
        self.terminal_output.setStyleSheet(
            "QPlainTextEdit { background: #101318; color: #d6e2d0; "
            "font-family: Consolas, 'Cascadia Mono', monospace; }"
        )
        layout.addWidget(self.terminal_output, 1)

        command_row = QHBoxLayout()
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("输入命令并按 Enter，例如：python --version")
        self.command_input.returnPressed.connect(self._send_terminal_command)
        self.send_command_button = QPushButton("执行")
        self.send_command_button.clicked.connect(self._send_terminal_command)
        self.clear_terminal_button = QPushButton("清屏")
        self.clear_terminal_button.clicked.connect(self.terminal_output.clear)
        command_row.addWidget(self.command_input, 1)
        command_row.addWidget(self.send_command_button)
        command_row.addWidget(self.clear_terminal_button)
        layout.addLayout(command_row)
        self.terminal_state = QLabel("终端状态：正在启动…")
        layout.addWidget(self.terminal_state)
        return page

    def _build_log_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        header = QHBoxLayout()
        header.addWidget(QLabel("程序运行日志（与命令行输出分开记录）"))
        header.addStretch(1)
        self.clear_logs = QPushButton("清空日志显示")
        header.addWidget(self.clear_logs)
        layout.addLayout(header)

        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.clear_logs.clicked.connect(self.logs.clear)
        self.logs.setMaximumBlockCount(10000)
        self.logs.setStyleSheet(
            "QPlainTextEdit { background: #101318; color: #d6dce5; "
            "font-family: Consolas, 'Cascadia Mono', monospace; }"
        )
        layout.addWidget(self.logs, 1)
        self.log_file_info = QLabel("日志文件：logs/openbodytrack.log（开启文件日志后生成）")
        layout.addWidget(self.log_file_info)
        return page

    def _append_log(self, line: str) -> None:
        self.logs.appendPlainText(line)

    def configure_logs(self) -> None:
        level = "DEBUG" if self.debug_check.isChecked() else "INFO"
        enabled = self.file_log_check.isChecked()
        configure_logging(level, enabled, Path("logs"))
        logging.getLogger().addHandler(self.log_handler)
        logger.info("日志设置已更新：级别=%s，文件日志=%s", level, enabled)
        self.log_file_info.setText(
            "日志文件：logs/openbodytrack.log（已启用，滚动保存）"
            if enabled else "日志文件：未启用，仅在本界面显示"
        )
        self.statusBar().showMessage(
            f"日志设置已更新：{level}；文件日志{'开启' if enabled else '关闭'}", 4000
        )

    def scan_cameras(self) -> None:
        self.scan_button.setEnabled(False)
        self.devices.clear()
        self.statusBar().showMessage("正在扫描摄像头，请稍候…")
        backend = str(self.backend.currentData())
        self.scanner = CameraScanner(self.scan_limit.value(), backend)
        self.scanner.signals.found.connect(self._scan_finished)
        self.scanner.start()
        logger.info("开始扫描摄像头，后端=%s，编号上限=%d",
                    backend, self.scan_limit.value())

    def _scan_finished(self, found: list) -> None:
        self.scan_button.setEnabled(True)
        for item in found:
            label = (f"摄像头 {item['index']} — {item['width']}×{item['height']} "
                     f"（{item['backend']}）")
            self.devices.addItem(label, item["index"])
        if found:
            self.statusBar().showMessage(f"扫描完成：找到 {len(found)} 个可用视频流")
            logger.info("摄像头扫描完成，可用视频流数量=%d", len(found))
        else:
            self.statusBar().showMessage("没有找到可读取画面的摄像头")
            logger.warning("摄像头扫描结束：没有找到可用视频流")
            QMessageBox.information(
                self, "摄像头扫描结果",
                "没有发现可读取画面的设备。请检查 Windows 摄像头隐私权限，"
                "切换采集后端后再扫描。"
            )

    def start_camera(self) -> None:
        if self.devices.count() == 0:
            QMessageBox.information(self, "尚未选择摄像头", "请先点击“扫描摄像头”。")
            return
        self.stop_camera()
        index = int(self.devices.currentData())
        backend = str(self.backend.currentData())
        try:
            self.capture = CameraCapture(
                f"camera-{index}", index, 1280, 720, 30, backend
            )
            self.capture.start()
            self.timer.start(15)
            logger.info("开始预览摄像头 index=%d backend=%s", index, backend)
            self.statusBar().showMessage(f"正在预览摄像头 {index}")
        except Exception as exc:
            self.capture = None
            logger.exception("打开摄像头 index=%d 失败", index)
            QMessageBox.critical(self, "摄像头打开失败", str(exc))

    def toggle_hands(self, enabled: bool) -> None:
        if enabled:
            try:
                self.hands = MediaPipeHandsDetector()
                logger.info("手部追踪已启用")
            except Exception as exc:
                self.hand_check.blockSignals(True)
                self.hand_check.setChecked(False)
                self.hand_check.blockSignals(False)
                QMessageBox.critical(self, "手部追踪初始化失败", str(exc))
                logger.exception("初始化手部追踪器失败")
        elif self.hands is not None:
            self.hands.close()
            self.hands = None
            logger.info("手部追踪已关闭")

    def toggle_ik(self, enabled: bool) -> None:
        if enabled:
            self.hand_ik.reset()
        logger.info("手部 IK %s", "已启用并重新校准" if enabled else "已关闭")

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
                landmarks, world_landmarks, handedness, elapsed = (
                    self.hands.process_detailed(frame)
                )
                self.hands.draw(frame, landmarks)
                if self.ik_check.isChecked():
                    ik_elapsed = 0.0
                    calibration_states = []
                    for hand_index, image_hand in enumerate(landmarks):
                        if hand_index >= len(world_landmarks):
                            calibration_states.append("缺少3D数据")
                            continue
                        label = "Unknown"
                        if hand_index < len(handedness):
                            classifications = handedness[hand_index].classification
                            if classifications:
                                label = classifications[0].label or "Unknown"
                        result = self.hand_ik.solve(
                            image_hand.landmark,
                            world_landmarks[hand_index].landmark,
                            handedness=label,
                        )
                        ik_elapsed += result.solve_ms
                        if not result.calibrated:
                            calibration_states.append(
                                f"{label}校准 {result.calibration_samples}/{self.hand_ik.calibration_frames}"
                            )
                            continue
                        calibration_states.append(f"{label}已校准")
                        frame_height, frame_width = frame.shape[:2]
                        points = [
                            (int(x * frame_width), int(y * frame_height))
                            for x, y in result.image_points
                        ]
                        for start, end in HAND_EDGES:
                            cv2.line(frame, points[start], points[end],
                                     (0, 220, 255), 2, cv2.LINE_AA)
                        for point in points:
                            cv2.circle(frame, point, 3, (0, 220, 255), -1, cv2.LINE_AA)
                    hand_text = (
                        f"检测到 {len(landmarks)} 只手 | 推理 {elapsed:.1f} ms "
                        f"| IK {ik_elapsed:.2f} ms | {' / '.join(calibration_states)}"
                    )
                else:
                    hand_text = f"检测到 {len(landmarks)} 只手 | 推理耗时 {elapsed:.1f} ms"
            except Exception:
                logger.exception("处理手部追踪画面时发生异常")
                hand_text = "手部追踪：发生错误（请查看运行日志）"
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
        backend_name = self.capture._capture.getBackendName()
        self.info.setText(
            f"摄像头：{self.capture.camera_id} | 实际采集后端：{backend_name} "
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

    def _start_terminal(self) -> None:
        if os.name == "nt":
            program = os.environ.get("COMSPEC", "cmd.exe")
            arguments = ["/Q"]
        else:
            program = os.environ.get("SHELL", "/bin/sh")
            arguments = ["-i"]
        self.terminal.start(program, arguments)

    def _terminal_encoding(self) -> str:
        return locale.getpreferredencoding(False) or "utf-8"

    def _read_terminal_stdout(self) -> None:
        data = bytes(self.terminal.readAllStandardOutput())
        self.terminal_output.moveCursor(QTextCursor.MoveOperation.End)
        self.terminal_output.insertPlainText(data.decode(self._terminal_encoding(), errors="replace"))
        self.terminal_output.ensureCursorVisible()

    def _read_terminal_stderr(self) -> None:
        data = bytes(self.terminal.readAllStandardError())
        self.terminal_output.moveCursor(self.terminal_output.textCursor().MoveOperation.End)
        self.terminal_output.insertPlainText(data.decode(self._terminal_encoding(), errors="replace"))
        self.terminal_output.ensureCursorVisible()

    def _send_terminal_command(self) -> None:
        command = self.command_input.text().strip()
        if not command:
            return
        if self.terminal.state() != QProcess.ProcessState.Running:
            self.terminal_output.appendPlainText("[终端未运行，正在重新启动]")
            self._start_terminal()
            return
        self.terminal_output.appendPlainText(f"> {command}")
        self.terminal.write((command + "\r\n").encode(self._terminal_encoding(), errors="replace"))
        self.command_input.clear()

    def _terminal_started(self) -> None:
        self.terminal_state.setText("终端状态：运行中")
        logger.info("系统命令行已启动")

    def _terminal_finished(self, exit_code: int, _status) -> None:
        self.terminal_state.setText(f"终端状态：已退出（代码 {exit_code}）")
        self.terminal_output.appendPlainText(f"[终端已退出，代码 {exit_code}]")

    def _terminal_error(self, _error) -> None:
        message = self.terminal.errorString()
        self.terminal_state.setText(f"终端启动失败：{message}")
        self.terminal_output.appendPlainText(f"[终端错误] {message}")
        logger.error("系统命令行启动失败：%s", message)

    def closeEvent(self, event) -> None:
        self.stop_camera()
        self.calibration_wizard.close_cameras()
        self.calibration_wizard.stop_tracking()
        if self.hands is not None:
            self.hands.close()
            self.hands = None
        if self.terminal.state() != QProcess.ProcessState.NotRunning:
            self.terminal.terminate()
            if not self.terminal.waitForFinished(1500):
                self.terminal.kill()
        logging.getLogger().removeHandler(self.log_handler)
        event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("OpenBodyTrack")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
