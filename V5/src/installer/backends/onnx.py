from shared.op_result import Issue

from ..hardware.nvidia import GPU
from ..hardware.probe_types import Device
from .models import Build, Candidate


def version_text(value, *, driver=False):
    if value is None:
        return "N/A"
    return f"{value[0]}.{value[1]:02}" if driver else f"{value[0]}.{value[1]}"


def cuda(gpu: GPU, minimum=(5, 0)) -> Candidate:
    def reject(code, **params):
        return Candidate(gpu.name, None, Issue(code, params=params), gpu)

    if gpu.sm is None:
        return reject("unknown_specs")
    if gpu.sm < minimum:
        return reject("low_sm", minimum=version_text(minimum))
    build, required = (
        (Build.CU130, (580, 65)) if gpu.sm >= (7, 5) else (Build.CU118, (520, 6))
    )
    if gpu.driver is None:
        return reject("unknown_specs")
    if gpu.driver < required:
        return reject("low_driver", minimum=version_text(required, driver=True))
    return Candidate(gpu.name, build, gpu=gpu)


def directml(device: Device) -> Candidate:
    if device.supported:
        return Candidate(device.name, Build.CPU)
    return Candidate(device.name, None, Issue("low_d3d"))
