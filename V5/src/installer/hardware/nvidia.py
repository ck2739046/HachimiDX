import csv
import re
import subprocess
from dataclasses import dataclass

from shared.op_result import OpResult, err, ok


@dataclass(frozen=True)
class GPU:
    name: str
    sm: tuple[int, int] | None
    driver: tuple[int, int] | None
    vram_mib: int | None


def _pair(value):
    if re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}", value):
        return tuple(map(int, value.split(".")))
    return None


def parse_gpus(text: str) -> list[GPU]:
    devices = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            parts = [
                s.strip()
                for s in next(csv.reader([line], skipinitialspace=True, strict=True))
            ]
        except csv.Error:
            parts = [line]
        name, sm, driver, memory = (parts + [""] * 4)[:4]
        mib = int(memory) if re.fullmatch("[0-9]{1,9}", memory) else None
        devices.append(GPU(name or "N/A", _pair(sm), _pair(driver), mib))
    return devices


def nvidia() -> OpResult[list[GPU]]:
    cmd = [
        "nvidia-smi",
        "--query-gpu=name,compute_cap,driver_version,memory.total",
        "--format=csv,noheader,nounits",
    ]
    try:
        process = subprocess.run(cmd, check=False, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return err(
            "nvidia-smi failed", code="probe_failed", api="nvidia-smi", error_raw=exc
        )
    if process.returncode:
        return err(
            "nvidia-smi failed",
            code="probe_failed",
            api="nvidia-smi",
            error_raw=process,
        )
    return ok(parse_gpus(process.stdout.decode("utf-8", "replace")))
