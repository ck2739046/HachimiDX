from shared.op_result import Issue

from ..hardware.probe_types import Device
from .models import Build, Candidate


def ncnn(device: Device) -> Candidate:
    # NCNN 用 Vulkan 队列计算，配套的 Torch 使用 CPU 版。
    if not device.supported:
        return Candidate(
            device.name,
            build=None,
            reason=Issue("backend.requirement.no_vulkan_compute_queue"),
        )
    return Candidate(device.name, build=Build.CPU)
