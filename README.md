# OpenBodyTrack

**面向实时 3D 重建、混合 VR 设备和无穿戴 VR 交互的开源多摄像头动捕项目。**

本项目以 Windows 桌面 GUI 为主要使用入口，界面采用中文。设计目标是不强制用户购买某一套 VR 硬件：既支持纯摄像头驱动虚拟设备，也支持实体头显、单侧/双侧手柄与摄像头混合追踪。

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
- **命令行终端**：内嵌系统命令行窗口。Windows 使用 cmd.exe，可运行诊断命令并查看输出。
- **运行日志**：独立显示程序内部日志，与终端输出分开；可切换 DEBUG 详细级别和滚动文件日志。

## 硬件兼容目标

OpenBodyTrack 采用硬件无关的逻辑设备角色，计划支持：

- 纯摄像头：由摄像头估计头部、双手和身体姿态，再由虚拟设备输出层提供相应 VR 设备姿态。
- 实体 HMD：实体头显提供头部锚点，摄像头补充身体和手部。
- 实体 HMD + 单侧手柄：实体设备拥有对应角色，摄像头补充缺失手部和身体追踪。
- 实体 HMD + 双手柄：实体设备提供头部和手腕锚点，摄像头补充手指、肘部、躯干和腿部。
- 额外实体 Tracker：实体 Tracker 优先占用对应身体角色，摄像头补齐未覆盖部位。

这些是项目的兼容目标，不代表当前版本已经具备 SteamVR/OpenXR 虚拟设备驱动。

## 当前实现状态

目前已有桌面 GUI、摄像头采集基础、MediaPipe 手部/人体 2D 适配器、单摄像头棋盘格内参标定，以及实验性的手部骨架约束。硬件无关设备层已提供逻辑角色、观测数据模型、时间戳新鲜度检查和实体设备优先的角色仲裁；实际 SteamVR/OpenXR 设备发现与虚拟设备注册仍未实现。

详细架构见 [docs/device-architecture.md](docs/device-architecture.md)，研发计划见 [docs/roadmap.md](docs/roadmap.md)。

## 开发者命令行入口

- `openbodytrack`：桌面 GUI
- `openbodytrack-cli`：多摄像头 2D 姿态预览
- `openbodytrack-camera-test`：摄像头诊断
- `openbodytrack-hands`：独立手部追踪测试

## 摄像头与 Windows Hello

采集后端支持自动选择、Windows Media Foundation 和 DirectShow。Windows Hello 兼容设备可能包含 RGB 和红外传感器，但并非所有设备都会把红外流暴露给普通桌面应用；MediaPipe Hands 主要面向可见光 RGB 图像，红外画面不保证稳定识别。
