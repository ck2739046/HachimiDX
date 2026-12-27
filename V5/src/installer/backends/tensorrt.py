from math import ceil

from shared.op_result import Issue

from ..hardware.nvidia import GPU
from .models import Candidate
from .onnx import cuda

# nvidia-smi 按整 MiB 报告显存。2.8 GiB 向上取整为 2868 MiB，显示值不参与判断。
MIN_MIB = ceil(2.8 * 1024)


def tensorrt(gpu: GPU) -> Candidate:
    candidate = cuda(gpu, minimum=(6, 0))
    if candidate.reason is not None:
        return candidate

    # TensorRT 额外要求显存达标。显存未知时 ONNX CUDA 仍有可能可用。
    if gpu.vram_mib is None:
        reason = Issue("backend.requirement.missing_gpu_specs")
    elif gpu.vram_mib < MIN_MIB:
        reason = Issue(
            "backend.requirement.insufficient_vram",
            params={"mib": gpu.vram_mib, "minimum_mib": MIN_MIB},
        )
    else:
        return candidate

    return Candidate(gpu.name, build=None, reason=reason, gpu=gpu)
