from dataclasses import dataclass, field
from typing import Literal

from shared.receipt import Backend

from ..backends.models import Build, Choice

# 主程序使用 Python 3.15，Full 和 Lite 共用下列包。
MAIN = (
    "PyQt6==6.7.1",
    "PyQt6-Qt6==6.7.3",
    "PyQt6-ElaWidgetTools==0.15.0",
    "pywin32==312",
    "psutil==7.2.2",
    "pydantic==2.14.4",
    "PyYAML==6.0.5",
    "numpy==2.5.5",
    "scipy==1.18.1",
    "matplotlib==3.11.2",
)
OPENCV = "opencv-python==5.1.0.95"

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
    source: Literal["pypi", "nvidia"] | Build = "pypi"
    conflicts: tuple[str, ...] = ()
    success_code: str = field(kw_only=True)


def main_packages(is_lite: bool) -> Install:
    packages = MAIN if is_lite else (*MAIN, OPENCV)
    return Install(packages, success_code="packages.main.install_success")


def inference_packages(choice: Choice) -> tuple[Install, ...]:
    """按安装顺序生成推理环境的依赖步骤，每一步对应一组 pip 参数。"""
    # cu118 需要成套使用较早的 Torch、图像处理库和 ONNX Runtime。
    build = Build(choice.build)
    if build == Build.CU118:
        torch_version, torchvision_version = "2.3.1", "0.18.1"
        image_packages = ("numpy==1.26.4", "opencv-python==4.11.0.86")
        runtime = "onnxruntime-gpu==1.18.1"
        runtime_success = "packages.onnxruntime.gpu_install_success"
    else:
        torch_version, torchvision_version = "2.11.0", "0.26.0"
        image_packages = ("numpy==2.4.6", OPENCV)
        # DirectML 和 NCNN 都使用 CPU 版 Torch，仍需按后端选择 Runtime。
        if build == Build.CU130:
            runtime = "onnxruntime-gpu==1.32.0"
            runtime_success = "packages.onnxruntime.gpu_install_success"
        elif choice.backend == Backend.DML:
            runtime = "onnxruntime-directml==1.24.4"
            runtime_success = "packages.onnxruntime.directml_install_success"
        else:
            runtime = "onnxruntime==1.20.1"
            runtime_success = "packages.onnxruntime.cpu_install_success"

    # 例如目标是 onnxruntime-gpu==1.32.0，冲突清单中只放 CPU 和 DirectML 包。
    runtime_name = runtime.partition("==")[0]
    conflicts = tuple(name for name in RUNTIMES if name != runtime_name)

    torch_packages = (
        f"torch=={torch_version}+{build}",
        f"torchvision=={torchvision_version}+{build}",
    )
    steps = [
        Install(
            torch_packages,
            source=build,
            success_code="packages.pytorch.install_success",
        ),
        Install(
            (*image_packages, *COMMON),
            success_code="packages.inference.common_install_success",
        ),
        Install((runtime,), conflicts=conflicts, success_code=runtime_success),
    ]

    # 旧版 TensorRT 由 legacy_trt 单独部署，这里只追加在线安装的包。
    if choice.backend == Backend.NCNN:
        steps.append(
            Install(
                ("ncnn==1.0.20261020", "pnnx==20260526"),
                success_code="packages.ncnn.install_success",
            )
        )
    elif choice.backend == Backend.TRT and build == Build.CU130:
        steps.append(
            Install(
                ("wheel-stub==0.5.0",),
                success_code="packages.wheel_stub.install_success",
            )
        )
        steps.append(
            Install(
                ("tensorrt==10.16.1.11",),
                source="nvidia",
                success_code="packages.tensorrt.install_success",
            )
        )

    return tuple(steps)
