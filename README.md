# OpenBodyTrack

**面向实时 3D 重建与 VR 的开源多摄像头动捕项目。**

本项目以 Windows 桌面 GUI 为主要使用入口，界面采用中文。用户无需通过命令行完成常规操作。

## Windows 安装与启动

建议使用 64 位 Python 3.11：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
openbodytrack
```

启动后提供三个独立页面：

- **主界面**：扫描摄像头、选择采集后端、预览画面、启用/关闭手部追踪。
- **命令行终端**：内嵌系统命令行窗口。Windows 使用 cmd.exe，可直接输入诊断命令并查看标准输出和错误输出。
- **运行日志**：独立显示程序内部日志，与终端输出分开；可在主界面切换 DEBUG 详细级别和滚动文件日志。

详细日志文件位于 `logs/openbodytrack.log`，开启文件日志后自动生成并滚动保留历史文件。

## 摄像头与 Windows Hello

采集后端支持自动选择、Windows Media Foundation 和 DirectShow。如果没有找到摄像头，可以切换后端再次扫描。Windows 设置中的“隐私和安全性 → 摄像头”必须允许桌面应用访问摄像头。

Windows Hello 兼容设备可能包含 RGB 和红外传感器，但并非所有设备都会把红外流暴露给普通桌面应用。OpenCV 摄像头编号不是稳定硬件 ID，也不能可靠判断 RGB / IR；请通过预览画面辨别。MediaPipe Hands 主要面向可见光 RGB 图像，红外画面即使能打开，也不保证能稳定识别手部。

## 开发者命令行入口

命令行工具保留给自动化和开发调试，日常使用请启动 GUI：

- `openbodytrack-cli`：从 YAML 配置启动多摄像头 2D 姿态预览
- `openbodytrack-camera-test`：命令行摄像头诊断
- `openbodytrack-hands`：独立手部追踪测试

## 当前研发阶段

已具备桌面 GUI、摄像头采集基础、MediaPipe 手部/人体 2D 适配器和单摄像头棋盘格内参标定工具。多摄像头外参标定、同步 3D 三角化、IK 和 SteamVR 输出仍在后续路线图中。

参阅 [docs/roadmap.md](docs/roadmap.md)。
