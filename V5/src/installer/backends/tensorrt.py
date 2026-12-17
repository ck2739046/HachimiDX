from shared.op_result import Issue

from ..hardware.nvidia import GPU
from .models import Candidate
from .onnx import cuda

MIN_MIB = 2.8 * 1024


def tensorrt(gpu: GPU) -> Candidate:
    candidate = cuda(gpu, minimum=(6, 0))
    if candidate.reason:
        return candidate
    if gpu.vram_mib is None:
        return Candidate(gpu.name, None, Issue("unknown_specs"), gpu)
    if gpu.vram_mib < MIN_MIB:
        return Candidate(
            gpu.name, None, Issue("low_memory", params={"mib": gpu.vram_mib}), gpu
        )
    return candidate
