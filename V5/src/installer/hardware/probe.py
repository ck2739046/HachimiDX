import json
import subprocess
from dataclasses import dataclass

from shared.layout import Layout
from shared.op_result import OpResult, err, ok

from .cpu import cpu_name
from .nvidia import GPU, nvidia
from .probe_types import Device


@dataclass(frozen=True)
class Hardware:
    cpu: OpResult[str]
    nvidia: OpResult[list[GPU]]
    d3d12: OpResult[list[Device]]
    vulkan: OpResult[list[Device]]


def _parse_devices(rows: object) -> list[Device] | None:
    """空列表表示没有设备。None 表示子进程返回的数据不符合约定。"""
    if not isinstance(rows, list):
        return None

    devices = []
    for row in rows:
        if not isinstance(row, dict):
            return None

        name = row.get("name")
        supported = row.get("supported")
        if not isinstance(name, str) or not name.strip():
            return None
        if not isinstance(supported, bool):
            return None

        devices.append(Device(name=name, supported=supported))
    return devices


def native(layout: Layout, api: str) -> OpResult[list[Device]]:
    """每个原生 API 使用独立进程，驱动崩溃或卡住只影响这一项。"""
    cmd = [str(layout.main_python_exe), "-m", "installer.hardware.native", api]
    try:
        proc = subprocess.run(
            cmd, check=False, cwd=layout.root / "src", capture_output=True, timeout=12
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return err(
            "Device probe failed", code="backend.probe.failed", api=api, error_raw=exc
        )

    # 退出码异常时保留完整进程结果，包括原始输出和错误信息。
    if proc.returncode != 0:
        return err(
            "Device probe failed", code="backend.probe.failed", api=api, error_raw=proc
        )

    try:
        rows = json.loads(proc.stdout)
    except (ValueError, RecursionError) as exc:
        return err(
            "Invalid probe JSON",
            code="backend.probe.failed",
            api=api,
            error_raw=(proc, exc),
        )

    # 进程正常退出且 JSON 可解析后，还要确认每台设备都包含名称和支持状态。
    devices = _parse_devices(rows)
    if devices is None:
        return err(
            "Device probe failed", code="backend.probe.failed", api=api, error_raw=proc
        )
    return ok(devices)


def probe(layout: Layout) -> Hardware:
    # 每项各自保留成功或失败结果。某一项失败时仍要继续探测其余硬件。
    return Hardware(
        cpu=cpu_name(),
        nvidia=nvidia(),
        d3d12=native(layout, "d3d12"),
        vulkan=native(layout, "vulkan"),
    )
