from shared.op_result import Issue

from ..hardware.nvidia import GPU
from ..hardware.probe_types import Device
from .models import Build, Candidate


def version_text(value: tuple[int, int] | None, *, driver: bool = False) -> str:
    if value is None:
        return "N/A"

    # 驱动 (520, 6) 显示为 520.06，计算能力 (6, 1) 显示为 6.1。
    major, minor = value
    if driver:
        return f"{major}.{minor:02}"
    return f"{major}.{minor}"


def cuda(gpu: GPU, minimum: tuple[int, int] = (5, 0)) -> Candidate:
    """ONNX CUDA 和 TensorRT 共用驱动判断，各自传入最低计算能力。"""

    def reject(code: str, **params) -> Candidate:
        reason = Issue(code, params=params)
        return Candidate(gpu.name, build=None, reason=reason, gpu=gpu)

    if gpu.sm is None:
        return reject("backend.requirement.missing_gpu_specs")
    if gpu.sm < minimum:
        return reject(
            "backend.requirement.compute_capability_too_low",
            minimum=version_text(minimum),
        )

    # 先按计算能力选定唯一的构建。驱动过旧时提示升级，不能退回低档构建。
    if gpu.sm >= (7, 5):
        build = Build.CU130
        minimum_driver = (580, 65)
    else:
        build = Build.CU118
        minimum_driver = (520, 6)

    if gpu.driver is None:
        return reject("backend.requirement.missing_gpu_specs")
    if gpu.driver < minimum_driver:
        required_version = version_text(minimum_driver, driver=True)
        return reject("backend.requirement.driver_too_old", minimum=required_version)

    return Candidate(gpu.name, build=build, gpu=gpu)


def directml(device: Device) -> Candidate:
    # DirectML 依赖 D3D12，安装时不需要 CUDA 版 Torch。
    if not device.supported:
        return Candidate(
            device.name,
            build=None,
            reason=Issue("backend.requirement.d3d12_feature_level_too_low"),
        )
    return Candidate(device.name, build=Build.CPU)
