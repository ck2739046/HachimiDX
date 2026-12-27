from decimal import ROUND_HALF_UP, Decimal

from shared.receipt import Backend

from ..backends.models import Candidate, Report
from ..backends.onnx import version_text
from .color import green, red, yellow


def format_backend_name(backend: Backend) -> str:
    # 菜单使用 CUDA 的标准拼写。安装记录仍使用枚举值 "ONNX Cuda"。
    if backend == Backend.CUDA:
        return "ONNX CUDA"
    return backend.value


def _vram_in_gb(mib: int) -> Decimal:
    """显存显示时才换算成 GB，按四舍五入保留一位小数。"""
    gigabytes = Decimal(mib) / 1024
    return gigabytes.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def format_device_details(ui, card: Candidate) -> str:
    if card.gpu is None:
        return card.name or ui.tr("backend.report.unknown_cpu")

    gpu = card.gpu
    memory = "N/A"
    if gpu.vram_mib is not None:
        memory = f"{_vram_in_gb(gpu.vram_mib)} GB"

    return ui.tr(
        "backend.report.gpu_details",
        name=card.name,
        memory=memory,
        sm=version_text(gpu.sm),
        driver=version_text(gpu.driver, driver=True),
    )


def show_backend_report(ui, report: Report) -> None:
    """打勾代表可以选择。黄色表示只有部分设备符合条件，或没有可用设备。"""
    name = format_backend_name(report.backend)
    # 探测失败时保留错误链。探测成功但没有设备时，才显示“未检测到显卡”。
    if report.failure is not None:
        ui.line(f"✗ {name}", red)
        ui.diagnostic(report.failure, prefix="    ")
        return
    if not report.available:
        ui.line(f"✗ {name}", yellow)
    else:
        all_supported = all(card.build is not None for card in report.devices)
        ui.line(f"✓ {name}", green if all_supported else yellow)

    if not report.devices:
        ui.line("    " + ui.tr("backend.report.no_gpu_detected"))
        return

    for card in report.devices:
        marker = "✓" if card.build is not None else "✗"
        device_details = format_device_details(ui, card)
        ui.line(f"    {marker} {device_details}")
        if card.reason is None:
            continue

        # 显存不足时同时显示原始 MiB 与换算值，保留判定结果里的原始参数。
        params = dict(card.reason.params)
        if card.reason.code == "backend.requirement.insufficient_vram":
            params["actual"] = _vram_in_gb(params["mib"])
            params["minimum"] = _vram_in_gb(params["minimum_mib"])
        cause = ui.tr(card.reason.code, **params)
        # 驱动提示已包含原因和升级建议，是完整的句子。
        if card.reason.code != "backend.requirement.driver_too_old":
            cause = ui.tr("backend.report.reason", reason=cause)
        ui.line("      " + cause, yellow)
