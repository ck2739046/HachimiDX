from shared.receipt import Backend

from ..hardware.probe import Hardware
from .models import Build, Candidate, Report
from .ncnn import ncnn
from .onnx import cuda, directml
from .tensorrt import tensorrt


def recommend(hw: Hardware) -> list[Report]:
    reports = []
    for backend, result, check in (
        (Backend.TRT, hw.nvidia, tensorrt),
        (Backend.CUDA, hw.nvidia, cuda),
        (Backend.DML, hw.d3d12, directml),
        (Backend.NCNN, hw.vulkan, ncnn),
    ):
        if result.is_ok:
            reports.append(
                Report(backend, tuple(check(device) for device in result.value))
            )
        else:
            reports.append(Report(backend, (), result))
    reports.append(Report(Backend.CPU, (Candidate(hw.cpu.value or "", Build.CPU),)))
    return reports
