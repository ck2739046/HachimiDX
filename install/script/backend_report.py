"""把后端检测结果渲染成带状态符号和缩进的行。"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

STATUS_OK = "\u2713"  # ✓
STATUS_FAIL = "\u2717"  # ✗

CHILD_INDENT = "    "
# 显卡行是「4 空格 + ✓/✗ + 空格」，名字从第 6 列开始；
# 原因行也缩进 6 格，让「原因/Reason」和显卡名对齐。
GPU_REASON_INDENT = CHILD_INDENT + "  "


@dataclass(slots=True, frozen=True)
class ReportLine:
    text: str
    is_warning: bool = False


def render_backend_block(
    texts: Any,
    backend_name: str,
    backend_reason: str | None,
    gpus: Sequence[Any] | None,
) -> list[ReportLine]:
    gpu_list = gpus or ()
    is_available = any(gpu.is_available for gpu in gpu_list)
    status = STATUS_OK if is_available else STATUS_FAIL
    lines = [ReportLine(f"{status} {backend_name}")]

    # backend_reason 只在后端不可用时非空
    if backend_reason:
        lines.append(
            ReportLine(
                f"{CHILD_INDENT}{texts.reason.format(reason=backend_reason)}"
            )
        )

    for gpu in gpu_list:
        gpu_status = STATUS_OK if gpu.is_available else STATUS_FAIL
        lines.append(ReportLine(f"{CHILD_INDENT}{gpu_status} {gpu.gpu_name}"))

        if not gpu.is_available:
            reason = gpu.reason or texts.unknown_reason
            lines.append(
                ReportLine(
                    f"{GPU_REASON_INDENT}{texts.reason.format(reason=reason)}",
                    is_warning=True,
                )
            )

    return lines


def render_cpu_block(texts: Any, cpu_name: str | None) -> list[ReportLine]:
    return [
        ReportLine(f"{STATUS_OK} {texts.onnx_cpu_backend}"),
        ReportLine(f"{CHILD_INDENT}{STATUS_OK} {cpu_name or texts.unknown_cpu}"),
    ]
