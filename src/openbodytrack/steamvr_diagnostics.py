"""Command-line diagnostic for SteamVR physical-device discovery."""

# ruff: noqa: I001 -- keep the explicit future/stdlib/project import grouping.

from __future__ import annotations

import argparse
import time

from openbodytrack.devices import DeviceRole, TrackingStatus
from openbodytrack.steamvr import (
    SteamVRConnectionError,
    SteamVRDependencyError,
    SteamVRDeviceSnapshot,
    SteamVRProvider,
)


_ROLE_LABELS = {
    DeviceRole.HMD: "头显",
    DeviceRole.LEFT_CONTROLLER: "左手柄",
    DeviceRole.RIGHT_CONTROLLER: "右手柄",
    DeviceRole.UNASSIGNED_CONTROLLER: "未分配手柄",
    DeviceRole.GENERIC_TRACKER: "通用 Tracker",
    DeviceRole.TRACKING_REFERENCE: "定位基站",
    DeviceRole.CHEST: "胸部",
    DeviceRole.WAIST: "腰部",
    DeviceRole.LEFT_ELBOW: "左肘",
    DeviceRole.RIGHT_ELBOW: "右肘",
    DeviceRole.LEFT_KNEE: "左膝",
    DeviceRole.RIGHT_KNEE: "右膝",
    DeviceRole.LEFT_FOOT: "左脚",
    DeviceRole.RIGHT_FOOT: "右脚",
}


def _format_vector(value: tuple[float, float, float] | None) -> str:
    if value is None:
        return "不可用"
    return f"({value[0]:+.3f}, {value[1]:+.3f}, {value[2]:+.3f})"


def _format_device(device: SteamVRDeviceSnapshot, show_serial: bool) -> str:
    connection = "已连接" if device.connected else "已断开"
    status = {
        TrackingStatus.TRACKING: "正常追踪",
        TrackingStatus.DEGRADED: "部分追踪",
        TrackingStatus.LOST: "追踪丢失",
        TrackingStatus.DISCONNECTED: "已断开",
    }[device.tracking_status]
    role = _ROLE_LABELS.get(device.role, device.role.value)
    lines = [
        f"[{device.device_index:02d}] {role} | {device.display_name}",
        f"    类别={device.device_class}  连接={connection}  状态={status}",
    ]
    if device.manufacturer:
        lines.append(f"    厂商={device.manufacturer}")
    if device.controller_type:
        lines.append(f"    控制器类型={device.controller_type}")
    if device.registered_device_type:
        lines.append(f"    注册类型={device.registered_device_type}")
    if show_serial and device.serial_number:
        lines.append(f"    序列号={device.serial_number}")
    if device.position_valid:
        lines.append(f"    位置(m)={_format_vector(device.position)}")
    elif device.orientation_valid:
        lines.append("    位置=无效（当前只有旋转追踪）")
    else:
        lines.append("    位姿=无效")
    if device.orientation_valid:
        q = device.orientation_xyzw
        lines.append(
            "    方向(x,y,z,w)="
            f"({q[0]:+.4f}, {q[1]:+.4f}, {q[2]:+.4f}, {q[3]:+.4f})"
        )
    if device.velocity_meters_per_second is not None:
        lines.append(
            f"    线速度(m/s)={_format_vector(device.velocity_meters_per_second)}"
        )
    if device.battery_fraction is not None:
        charging = "，充电中" if device.charging else ""
        lines.append(f"    电量={device.battery_fraction * 100:.0f}%{charging}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="发现 SteamVR 实体头显、手柄、Tracker 并读取实时位姿。"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="只扫描并输出一次；默认持续刷新设备状态。",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.10,
        help="持续扫描刷新间隔，单位秒，默认 0.10。",
    )
    parser.add_argument(
        "--origin",
        choices=("standing", "seated"),
        default="standing",
        help="SteamVR 追踪坐标原点，默认 standing。",
    )
    parser.add_argument(
        "--hide-serial",
        action="store_true",
        help="隐藏设备序列号。",
    )
    args = parser.parse_args()

    if args.interval < 0.02:
        parser.error("--interval must be at least 0.02 seconds")

    provider = SteamVRProvider(tracking_origin=args.origin)
    try:
        provider.connect()
        print("SteamVR 连接成功。按 Ctrl+C 退出。")
        while True:
            devices = provider.poll()
            connected = [device for device in devices if device.connected]
            tracking = [
                device for device in connected
                if device.tracking_status is TrackingStatus.TRACKING
            ]
            print(
                f"\n设备总数={len(devices)}  已连接={len(connected)}  "
                f"正常追踪={len(tracking)}"
            )
            if not devices:
                print("暂未发现 HMD、控制器、Generic Tracker 或定位基站。")
            for device in devices:
                print(_format_device(device, show_serial=not args.hide_serial))
            if args.once:
                break
            time.sleep(args.interval)
    except (SteamVRDependencyError, SteamVRConnectionError) as exc:
        parser.exit(2, f"SteamVR 连接失败：{exc}\n")
    except KeyboardInterrupt:
        print("\n已停止 SteamVR 设备扫描。")
    finally:
        provider.close()


if __name__ == "__main__":
    main()
