from decimal import ROUND_HALF_UP, Decimal

from shared.receipt import Backend

from ..backends.models import Candidate, Report
from ..backends.onnx import version_text
from .color import green, red, yellow


def label(backend):
    return "ONNX CUDA" if backend == Backend.CUDA else backend.value


def gb(mib):
    return (Decimal(mib) / 1024).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def details(ui, card: Candidate):
    if card.gpu is None:
        return card.name or ui.tr("cpu_unknown")
    gpu = card.gpu
    memory = "N/A" if gpu.vram_mib is None else f"{gb(gpu.vram_mib)} GB"
    return ui.tr(
        "details",
        name=card.name,
        memory=memory,
        sm=version_text(gpu.sm),
        driver=version_text(gpu.driver, driver=True),
    )


def render(ui, report: Report):
    available = bool(report.groups)
    complete = available and all(card.build for card in report.devices)
    color = red if report.failure else green if complete else yellow
    print(color(f"{'✓' if available else '✗'} {label(report.backend)}"))
    if report.failure:
        ui.diagnostic(report.failure, prefix="    ")
    elif not report.devices:
        print("    " + ui.tr("empty"))
    for card in report.devices:
        print(f"    {'✓' if card.build else '✗'} {details(ui, card)}")
        if card.reason:
            params = dict(card.reason.params)
            if card.reason.code == "low_memory":
                params["actual"] = gb(params["mib"])
            cause = ui.tr(card.reason.code, **params)
            print(yellow("      " + ui.tr("reason", reason=cause)))
