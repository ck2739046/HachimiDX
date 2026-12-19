from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    """原生探测结果。supported 分别对应 D3D12 12_0 支持或 Vulkan 计算队列可用。"""

    name: str
    supported: bool
