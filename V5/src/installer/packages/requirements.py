from dataclasses import dataclass
from typing import Literal

from shared.receipt import Backend

from ..backends.models import Build, Choice

# 主程序使用 Python 3.15。先安装 Qt，再从 assets 加载 Ela wheel。
MAIN = (
    "PyQt6==6.7.1",
    "PyQt6-Qt6==6.7.3",
    "pywin32==312",
    "psutil==7.2.2",
    "pydantic==2.14.4",
    "PyYAML==6.0.5",
    "numpy==2.5.5",
    "scipy==1.18.1",
    "matplotlib==3.11.2",
)
OPENCV = "opencv-python==5.1.0.95"
ELA = (
    "pyqt6-elawidgettools-0.15.0/wheel/"
    "pyqt6_elawidgettools-0.15.0-cp38-abi3-win_amd64.whl"
)

# 推理环境使用 Python 3.11，各后端共用下列包。
COMMON = (
    "ultralytics==8.4.249",
    "onnx==1.17.0",
    "onnxslim==0.1.95",
    "lap==0.5.14",
    "filterpy==2.0.0",
)

# 三种发行包会写入同一个 onnxruntime 目录，只能保留一种。
RUNTIMES = ("onnxruntime", "onnxruntime-gpu", "onnxruntime-directml")

# 重装后端时连本次选择的目标包也要一起清理。
REMOVE = (
    *RUNTIMES,
    "torch",
    "torchvision",
    "opencv-python",
    "tensorrt",
    "tensorrt_cu12",
    "tensorrt_cu12_bindings",
    "tensorrt_cu12_libs",
    "tensorrt_cu13",
    "tensorrt_cu13_bindings",
    "tensorrt_cu13_libs",
    "ncnn",
    "pnnx",
)


@dataclass(frozen=True)
class Install:
    """一次 pip 安装。packages 可带版本号，conflicts 只写互斥的包名。"""

    packages: tuple[str, ...]
    source: Literal["pypi", "ela", "nvidia"] | Build = "pypi"
    conflicts: tuple[str, ...] = ()


def main_packages(is_lite: bool) -> tuple[Install, ...]:
    packages = MAIN if is_lite else (*MAIN, OPENCV)
    return (Install(packages), Install((ELA,), source="ela"))


def inference_packages(choice: Choice) -> tuple[Install, ...]:
    build = Build(choice.build)
    if build == Build.CU118:
        torch_version, torchvision_version = "2.3.1", "0.18.1"
        image_packages = ("numpy==1.26.4", "opencv-python==4.11.0.86")
        runtime = "onnxruntime-gpu==1.18.1"
    else:
        torch_version, torchvision_version = "2.11.0", "0.26.0"
        image_packages = ("numpy==2.4.6", OPENCV)
        if build == Build.CU130:
            runtime = "onnxruntime-gpu==1.32.0"
        elif choice.backend == Backend.DML:
            runtime = "onnxruntime-directml==1.24.4"
        else:
            runtime = "onnxruntime==1.20.1"

    # 例如目标是 onnxruntime-gpu==1.32.0，冲突清单中只放 CPU 和 DirectML 包。
    runtime_name = runtime.partition("==")[0]
    conflicts = tuple(name for name in RUNTIMES if name != runtime_name)

    torch_packages = (
        f"torch=={torch_version}+{build}",
        f"torchvision=={torchvision_version}+{build}",
    )
    steps = [
        Install(torch_packages, source=build),
        Install((*image_packages, *COMMON)),
        Install((runtime,), conflicts=conflicts),
    ]

    # 旧版 TensorRT 由 legacy_trt 单独部署，这里只追加在线安装的包。
    if choice.backend == Backend.NCNN:
        steps.append(Install(("ncnn==1.0.20261020", "pnnx==20260526")))
    elif choice.backend == Backend.TRT and build == Build.CU130:
        steps.append(Install(("wheel-stub==0.5.0",)))
        steps.append(Install(("tensorrt==10.16.1.11",), source="nvidia"))

    return tuple(steps)
