from shared.op_result import Issue

from ..hardware.probe_types import Device
from .models import Build, Candidate


def ncnn(device: Device) -> Candidate:
    if device.supported:
        return Candidate(device.name, Build.CPU)
    return Candidate(device.name, None, Issue("no_compute"))
