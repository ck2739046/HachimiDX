"""Exact pins from 02-installation. Only the selected Torch index provides the build suffix."""

from dataclasses import dataclass

from shared.receipt import Backend

from ..backends.models import Build, Choice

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
COMMON = (
    "ultralytics==8.4.240",
    "onnx==1.17.0",
    "onnxslim==0.1.95",
    "lap==0.5.14",
    "filterpy==2.0.0",
)
RUNTIMES = ("onnxruntime", "onnxruntime-gpu", "onnxruntime-directml")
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
    packages: tuple[str, ...]
    source: str = "pypi"
    conflicts: tuple[str, ...] = ()


def inference_packages(choice: Choice) -> tuple[Install, ...]:
    build = choice.build
    if build == Build.CU118:
        torch, vision = "2.3.1", "0.18.1"
        base = ("numpy==1.26.4", "opencv-python==4.11.0.86")
        runtime = "onnxruntime-gpu==1.18.1"
    else:
        torch, vision = "2.11.0", "0.26.0"
        base = ("numpy==2.4.6", OPENCV)
        if build == Build.CU130:
            runtime = "onnxruntime-gpu==1.32.0"
        elif choice.backend == Backend.DML:
            runtime = "onnxruntime-directml==1.24.4"
        else:
            runtime = "onnxruntime==1.20.1"
    conflicts = tuple(name for name in RUNTIMES if name != runtime.split("==")[0])
    steps = [
        Install((f"torch=={torch}+{build}", f"torchvision=={vision}+{build}"), "torch"),
        Install((*base, *COMMON)),
        Install((runtime,), conflicts=conflicts),
    ]
    if choice.backend == Backend.NCNN:
        steps.append(Install(("ncnn==1.0.20261020", "pnnx==20260526")))
    elif choice.backend == Backend.TRT and build == Build.CU130:
        steps.extend(
            (
                Install(("wheel-stub==0.5.0",)),
                Install(("tensorrt==10.16.1.11",), "nvidia"),
            )
        )
    return tuple(steps)
