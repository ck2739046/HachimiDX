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


def native(layout: Layout, api: str) -> OpResult[list[Device]]:
    cmd = [str(layout.main), "-m", "installer.hardware.native", api]
    try:
        proc = subprocess.run(
            cmd, check=False, cwd=layout.root / "src", capture_output=True, timeout=12
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return err("Device probe failed", code="probe_failed", api=api, error_raw=exc)
    if proc.returncode == 0:
        try:
            rows = json.loads(proc.stdout)
        except (ValueError, RecursionError) as exc:
            return err(
                "Invalid probe JSON",
                code="probe_failed",
                api=api,
                error_raw=(proc, exc),
            )
        if isinstance(rows, list) and all(
            isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and row["name"].strip()
            and isinstance(row.get("supported"), bool)
            for row in rows
        ):
            return ok([Device(row["name"], row["supported"]) for row in rows])
    return err("Device probe failed", code="probe_failed", api=api, error_raw=proc)


def probe(layout: Layout) -> Hardware:
    return Hardware(
        cpu_name(), nvidia(), native(layout, "d3d12"), native(layout, "vulkan")
    )
