from shared.receipt import Backend

from ..hardware.probe import Hardware
from .models import Build, Candidate, Report
from .ncnn import ncnn
from .onnx import cuda, directml
from .tensorrt import tensorrt


def recommend(hw: Hardware) -> list[Report]:
    """按菜单推荐顺序生成报告，第一项可用后端即为默认选项。"""
    # NVIDIA 只探测一次。两种后端各自判断同一份显卡信息。
    checks = (
        (Backend.TRT, hw.nvidia, tensorrt),
        (Backend.CUDA, hw.nvidia, cuda),
        (Backend.DML, hw.d3d12, directml),
        (Backend.NCNN, hw.vulkan, ncnn),
    )

    reports = []
    for backend, probe_result, check_device in checks:
        if not probe_result.is_ok:
            reports.append(Report(backend, devices=(), failure=probe_result))
            continue

        # 保留未达标的显卡，检测摘要需要逐张解释原因。
        candidates = []
        for device in probe_result.value:
            candidates.append(check_device(device))
        reports.append(Report(backend, devices=tuple(candidates)))

    # CPU 型号只用于显示。即使读取失败，菜单也始终有 ONNX CPU 可选。
    cpu_name = hw.cpu.value or ""
    cpu = Candidate(cpu_name, build=Build.CPU)
    reports.append(Report(Backend.CPU, devices=(cpu,)))
    return reports
