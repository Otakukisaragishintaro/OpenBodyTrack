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

## VR 硬件兼容目标

OpenBodyTrack 采用硬件无关的逻辑设备角色，计划支持：

- 纯摄像头：由摄像头估计头部、双手和身体姿态，再由虚拟设备输出层提供相应 VR 设备姿态。
- 实体 HMD：实体头显提供头部锚点，摄像头补充身体和手部。
- 实体 HMD + 单侧手柄：实体设备拥有对应角色，摄像头补充缺失手部和身体追踪。
- 实体 HMD + 双手柄：实体设备提供头部和手腕锚点，摄像头补充手指、肘部、躯干和腿部。
- 额外实体 Tracker：实体 Tracker 优先占用对应身体角色，摄像头补齐未覆盖部位。

这些是项目的兼容目标；实际虚拟 HMD、虚拟手柄和虚拟 Tracker 注册仍在开发中。

## SteamVR 实体设备测试

SteamVR 支持是可选安装项，不会影响纯摄像头模式。先启动 SteamVR 并确认设备已完成连接，然后在仓库目录的 PowerShell 中运行：

```powershell
pip install -e ".[dev,steamvr]"
openbodytrack-steamvr --once
```

持续刷新设备状态：

```powershell
openbodytrack-steamvr --interval 0.1 --hide-serial
```

诊断会列出 HMD、左/右手柄、未分配手柄、Generic Tracker 和定位基站，并报告连接状态、追踪状态、位置、方向和可用的设备信息。当前 Generic Tracker 会先显示为通用 Tracker，不会擅自将它判断为腰部或脚部设备。首次测试建议使用 `--once`；如需分享输出，请加 `--hide-serial` 隐藏设备序列号。

该诊断只读取实体设备，不会创建虚拟设备，也不会改变 SteamVR 设置。没有 SteamVR 时，OpenBodyTrack 的主 GUI 和摄像头功能仍可正常使用。

## 当前实现状态

目前已有桌面 GUI、摄像头采集基础、MediaPipe 手部/人体 2D 适配器、单摄像头棋盘格内参标定、实验性的手部骨架约束，以及硬件无关设备仲裁层。新增的 SteamVR provider 可以枚举实体设备并读取姿态；相机/SteamVR 坐标对齐、OpenXR provider、虚拟设备注册和控制器输入合成仍未实现。

详细架构见 [docs/device-architecture.md](docs/device-architecture.md)，研发计划见 [docs/roadmap.md](docs/roadmap.md)。

## 开发者命令行入口

- `openbodytrack`：桌面 GUI
- `openbodytrack-cli`：多摄像头 2D 姿态预览
- `openbodytrack-camera-test`：摄像头诊断
- `openbodytrack-hands`：独立手部追踪测试
- `openbodytrack-steamvr`：SteamVR 实体设备发现与姿态诊断

## 摄像头与 Windows Hello

采集后端支持自动选择、Windows Media Foundation 和 DirectShow。Windows Hello 兼容设备可能包含 RGB 和红外传感器，但并非所有设备都会把红外流暴露给普通桌面应用；MediaPipe Hands 主要面向可见光 RGB 图像，红外画面不保证稳定识别。
