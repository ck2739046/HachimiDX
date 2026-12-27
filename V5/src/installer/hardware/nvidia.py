import csv
import re
import subprocess
from dataclasses import dataclass

from shared.op_result import OpResult, err, ok


@dataclass(frozen=True)
class GPU:
    """nvidia-smi 返回的单卡信息。无法解析的数值用 None 表示，保留其余字段。"""

    name: str
    sm: tuple[int, int] | None
    driver: tuple[int, int] | None
    vram_mib: int | None


def _parse_version_pair(value: str) -> tuple[int, int] | None:
    # 驱动版本按整数分段比较，例如 520.06 对应 (520, 6)，低于 (520, 10)。
    if not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}", value):
        return None
    major, minor = value.split(".")
    return int(major), int(minor)


def parse_gpus(text: str) -> list[GPU]:
    devices = []
    for line in text.splitlines():
        if not line.strip():
            continue
        # 单独解析每一行，某张卡的 CSV 损坏不会导致其他卡消失。
        try:
            reader = csv.reader([line], skipinitialspace=True, strict=True)
            columns = next(reader)
            fields = [column.strip() for column in columns]
        except csv.Error:
            fields = [line]

        # 查询顺序固定为名称、计算能力、驱动和总显存。补齐末尾缺失的列。
        while len(fields) < 4:
            fields.append("")
        name, sm_text, driver_text, memory_text = fields[:4]

        # 显存可能为 N/A。保留计算能力和驱动信息，供 ONNX CUDA 单独判断。
        vram_mib = None
        if re.fullmatch("[0-9]{1,9}", memory_text):
            vram_mib = int(memory_text)

        gpu = GPU(
            name=name or "N/A",
            sm=_parse_version_pair(sm_text),
            driver=_parse_version_pair(driver_text),
            vram_mib=vram_mib,
        )
        devices.append(gpu)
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
            "nvidia-smi failed",
            code="backend.probe.failed",
            api="nvidia-smi",
            error_raw=exc,
        )

    if process.returncode != 0:
        return err(
            "nvidia-smi failed",
            code="backend.probe.failed",
            api="nvidia-smi",
            error_raw=process,
        )

    output = process.stdout.decode("utf-8", errors="replace")
    return ok(parse_gpus(output))
