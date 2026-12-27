from dataclasses import dataclass
from enum import StrEnum

from shared.op_result import Issue, OpResult
from shared.receipt import Backend

from ..hardware.nvidia import GPU


class Build(StrEnum):
    """Torch 和 TorchVision 的构建后缀。DML 和 NCNN 也使用 CPU 版 Torch。"""

    CPU = "cpu"
    CU118 = "cu118"
    CU130 = "cu130"


@dataclass(frozen=True)
class Choice:
    """用户选择的安装组合。安装时不绑定具体显卡。"""

    backend: Backend
    build: Build

    @property
    def is_compatible(self) -> bool:
        if self.backend not in Backend or self.build not in Build:
            return False
        if self.backend in (Backend.TRT, Backend.CUDA):
            return self.build in (Build.CU118, Build.CU130)
        return self.build == Build.CPU

    @property
    def is_legacy_trt(self) -> bool:
        return self.backend == Backend.TRT and self.build == Build.CU118


@dataclass(frozen=True)
class Candidate:
    """一台设备的判定结果。不可用时 build 为 None，reason 说明原因。"""

    name: str
    build: Build | None
    reason: Issue | None = None
    # 只有 NVIDIA 探测会提供计算能力、驱动和显存。
    gpu: GPU | None = None


@dataclass(frozen=True)
class Report:
    """一个后端的所有设备。探测失败和成功但没有设备要分别展示。"""

    backend: Backend
    devices: tuple[Candidate, ...]
    failure: OpResult | None = None

    @property
    def available(self) -> bool:
        return any(device.build is not None for device in self.devices)

    @property
    def groups(self) -> dict[Build, list[Candidate]]:
        """按构建版本合并可用设备。字典保留首次出现的顺序，供菜单按索引选择。"""
        groups = {}
        for device in self.devices:
            build = device.build
            if build is None:
                continue

            if build not in groups:
                groups[build] = []
            groups[build].append(device)
        return groups
