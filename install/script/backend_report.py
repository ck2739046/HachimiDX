"""把后端检测结果渲染成带状态符号、颜色和缩进的行。"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

from .color import green, red, yellow
from .op_result import OpResult

STATUS_OK = "\u2713"  # ✓
STATUS_FAIL = "\u2717"  # ✗

CHILD_INDENT = "    "
# 显卡行是「4 空格 + ✓/✗ + 空格」，名字从第 6 列开始；
# 原因行也缩进 6 格，让「原因/Reason」和显卡名对齐。
GPU_REASON_INDENT = CHILD_INDENT + "  "


class BackendStatus(Enum):
    """一个后端检测段的状态；符号和颜色都由它决定。"""

    OK = auto()  # ✓ 绿：有显卡且全部可用
    PARTIAL = auto()  # ✓ 黄：部分显卡可用
    UNAVAILABLE = auto()  # ✗ 黄：检测成功但没有可用显卡
    ERROR = auto()  # ✗ 红：检测失败


_SYMBOL = {
    BackendStatus.OK: STATUS_OK,
    BackendStatus.PARTIAL: STATUS_OK,
    BackendStatus.UNAVAILABLE: STATUS_FAIL,
    BackendStatus.ERROR: STATUS_FAIL,
}

_COLOR = {
    BackendStatus.OK: green,
    BackendStatus.PARTIAL: yellow,
    BackendStatus.UNAVAILABLE: yellow,
    BackendStatus.ERROR: red,
}


@dataclass(slots=True, frozen=True)
class BackendReport:
    """一次后端检测的结果段：名字、状态、不可用原因和显卡列表。"""

    name: str
    status: BackendStatus
    reason: str | None
    gpus: tuple[Any, ...]

    @property
    def is_available(self) -> bool:
        return self.status in (BackendStatus.OK, BackendStatus.PARTIAL)


def build_backend_report(
    texts: Any,
    name: str,
    result: OpResult[Any],
) -> BackendReport:
    gpus = tuple(result.value or ()) if result.is_ok else ()

    if not result.is_ok:
        status = BackendStatus.ERROR
        reason = result.error_msg or texts.unknown_detection_error
    else:
        # 检测成功：reason 只在没有显卡（没有可选项）时给出
        reason = None if gpus else texts.no_gpu_detected
        if gpus and all(gpu.is_available for gpu in gpus):
            status = BackendStatus.OK
        elif any(gpu.is_available for gpu in gpus):
            status = BackendStatus.PARTIAL
        else:
            status = BackendStatus.UNAVAILABLE

    return BackendReport(name=name, status=status, reason=reason, gpus=gpus)


@dataclass(slots=True, frozen=True)
class ReportLine:
    # color 接收 color.py 里的 green/yellow/red；None 表示不上色（白字）
    text: str
    color: Callable[[str], str] | None = None


def render_backend_block(texts: Any, report: BackendReport) -> list[ReportLine]:
    lines = [
        ReportLine(
            f"{_SYMBOL[report.status]} {report.name}",
            color=_COLOR[report.status],
        )
    ]

    # reason 只在后端不可用时非空
    if report.reason:
        lines.append(
            ReportLine(f"{CHILD_INDENT}{texts.reason.format(reason=report.reason)}")
        )

    for gpu in report.gpus:
        gpu_status = STATUS_OK if gpu.is_available else STATUS_FAIL
        lines.append(ReportLine(f"{CHILD_INDENT}{gpu_status} {gpu.gpu_name}"))

        if not gpu.is_available:
            reason = gpu.reason or texts.unknown_reason
            lines.append(
                ReportLine(
                    f"{GPU_REASON_INDENT}{texts.reason.format(reason=reason)}",
                    color=yellow,
                )
            )

    return lines


def render_cpu_block(
    texts: Any,
    cpu_name: str | None,
    color: Callable[[str], str],
) -> list[ReportLine]:
    return [
        ReportLine(f"{STATUS_OK} {texts.onnx_cpu_backend}", color=color),
        ReportLine(f"{CHILD_INDENT}{STATUS_OK} {cpu_name or texts.unknown_cpu}"),
    ]
