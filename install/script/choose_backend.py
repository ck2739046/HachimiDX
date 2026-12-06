import sys
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any

from .backend_report import (
    BackendReport,
    ReportLine,
    build_backend_report,
    render_backend_block,
    render_cpu_block,
)
from .color import cyan, green, yellow
from .console_input import choose
from .detect_cpu import get_cpu_name
from .detect_ncnn import detect_ncnn_availability
from .detect_nvidia import get_nvidia_gpu_info
from .detect_onnx_cuda import (
    OnnxCudaGpuDetection,
    detect_onnx_cuda_availability,
)
from .detect_onnx_cuda import (
    onnx_cuda_config as OnnxCudaConfig,
)
from .detect_onnx_dml import detect_dml_availability
from .detect_trt import (
    TensorRTGpuDetection,
    detect_trt_availability,
)
from .detect_trt import (
    tensorrt_config as TensorRTConfig,
)
from .op_result import OpResult, err, ok


@dataclass(slots=True, frozen=True)
class BackendChoice:
    backend: str
    tensorrt_config: TensorRTConfig | None = None
    onnx_cuda_config: OnnxCudaConfig | None = None


def choose_backend(T) -> OpResult[BackendChoice]:
    print("\n-----\n")
    print(cyan(T.choose_backend.detect_start))

    nvidia_result = get_nvidia_gpu_info()
    if nvidia_result.is_ok and nvidia_result.value is not None:
        gpus = nvidia_result.value
        trt_result = _safe_detect(
            T,
            "TensorRT",
            lambda current_text: detect_trt_availability(current_text, gpus),
        )
        onnx_cuda_result = _safe_detect(
            T,
            "ONNX CUDA",
            lambda current_text: detect_onnx_cuda_availability(current_text, gpus),
        )
    else:
        trt_result = err(T.choose_backend.nvidia_info_failed, inner=nvidia_result)
        onnx_cuda_result = err(T.choose_backend.nvidia_info_failed, inner=nvidia_result)
    dml_result = _safe_detect(
        T,
        "ONNX DML",
        detect_dml_availability,
    )
    ncnn_result = _safe_detect(
        T,
        "NCNN",
        detect_ncnn_availability,
    )

    # CPU 名称只用于展示，读取失败时 value 为 None
    cpu_name = get_cpu_name().value

    sections = [
        ("trt", T.choose_backend.trt_backend, trt_result),
        ("onnx_cuda", T.choose_backend.onnx_cuda_backend, onnx_cuda_result),
        ("onnx_dml", T.choose_backend.onnx_dml_backend, dml_result),
        ("ncnn", T.choose_backend.ncnn_backend, ncnn_result),
    ]
    reports = {
        key: build_backend_report(T.choose_backend, name, result)
        for key, name, result in sections
    }
    availability = {key: report.is_available for key, report in reports.items()}
    availability["onnx_cpu"] = True

    _print_summary(T, list(reports.values()), cpu_name)

    backend = _ask_backend(T, availability)
    if backend == "onnx_cuda":
        config_result = _choose_onnx_cuda_config(T, onnx_cuda_result)
        if not config_result.is_ok:
            return err(T.choose_backend.onnx_cuda_selection_failed, inner=config_result)
        return ok(
            BackendChoice(
                backend="onnx_cuda",
                onnx_cuda_config=config_result.value,
            )
        )
    if backend != "trt":
        return ok(BackendChoice(backend=backend))

    # 特例: TensorRT 可能需要进一步选择 GPU 配置
    config_result = _choose_tensorrt_config(T, trt_result)
    if not config_result.is_ok:
        return err(T.choose_backend.trt_selection_failed, inner=config_result)

    return ok(BackendChoice(backend="trt", tensorrt_config=config_result.value))


def _safe_detect(
    T,
    backend_name: str,
    detector: Callable[[Any], OpResult[Any]],
) -> OpResult[Any]:
    try:
        return detector(T)
    except Exception as e:
        return err(
            T.choose_backend.detection_exception.format(
                backend=backend_name,
                error=e,
            ),
            error_raw=e,
        )


def _print_lines(lines: list[ReportLine]) -> None:
    for line in lines:
        print(line.color(line.text) if line.color else line.text)


def _print_summary(
    T,
    reports: list[BackendReport],
    cpu_name: str | None,
) -> None:
    print("\n-----\n")
    print(T.choose_backend.summary_title)
    print()

    for report in reports:
        _print_lines(render_backend_block(T.choose_backend, report))
        print()

    # CPU 后端恒可用；名字读不到只影响展示，用黄色提示
    cpu_color = green if cpu_name else yellow
    _print_lines(render_cpu_block(T.choose_backend, cpu_name, cpu_color))


def _ask_backend(
    T,
    availability: dict[str, bool],
) -> str:
    backend_order = ["trt", "onnx_cuda", "onnx_dml", "ncnn", "onnx_cpu"]
    labels = {
        "trt": T.choose_backend.trt_backend,
        "onnx_cuda": T.choose_backend.onnx_cuda_backend,
        "onnx_dml": T.choose_backend.onnx_dml_backend,
        "ncnn": T.choose_backend.ncnn_backend,
        "onnx_cpu": T.choose_backend.onnx_cpu_backend,
    }
    # 不可用的后端只在检测摘要里展示，不进入选择菜单
    selectable = [backend for backend in backend_order if availability[backend]]
    default_backend = selectable[0]

    options = [
        T.choose_backend.backend_option.format(backend=labels[backend])
        for backend in selectable
    ]

    selected = choose(
        T=T,
        options=options,
        default_index=0,
        pre_text=T.choose_backend.backend_pre_text,
        post_text=T.choose_backend.backend_post_text.format(
            backend=labels[default_backend]
        ),
    )
    if selected == -1:
        sys.exit(0)

    return selectable[selected]


def format_vram(vram_mib: int) -> str:
    text = f"{vram_mib / 1024:.1f}"
    return text.removesuffix(".0")


def format_compute_cap(compute_capability: tuple[int, int]) -> str:
    return f"{compute_capability[0]}.{compute_capability[1]}"


def format_driver(driver_version: tuple[int, int]) -> str:
    return f"{driver_version[0]}.{driver_version[1]:02d}"


def _choose_tensorrt_config(
    T,
    result: OpResult[Any],
) -> OpResult[TensorRTConfig]:
    if not result.is_ok or result.value is None:
        return err(T.choose_backend.trt_not_available)

    candidates: list[TensorRTGpuDetection] = [
        gpu for gpu in result.value if gpu.is_available and gpu.config is not None
    ]
    if not candidates:
        return err(T.choose_backend.trt_not_available)

    config_groups: dict[tuple[Any, ...], list[TensorRTGpuDetection]] = {}
    for gpu in candidates:
        key = tuple(getattr(gpu.config, field.name) for field in fields(TensorRTConfig))
        config_groups.setdefault(key, []).append(gpu)

    if len(config_groups) == 1:
        return ok(candidates[0].config)

    options = [
        T.choose_backend.trt_gpu_option.format(
            gpu_name=gpu.gpu_name,
            vram=format_vram(gpu.vram_mib),
            compute_cap=format_compute_cap(gpu.compute_capability),
            driver=format_driver(gpu.driver_version),
        )
        for gpu in candidates
    ]
    selected = choose(
        T=T,
        options=options,
        default_index=0,
        pre_text=T.choose_backend.trt_gpu_pre_text,
    )
    if selected == -1:
        sys.exit(0)
    return ok(candidates[selected].config)


def _choose_onnx_cuda_config(
    T,
    result: OpResult[Any],
) -> OpResult[OnnxCudaConfig]:
    if not result.is_ok or result.value is None:
        return err(T.choose_backend.onnx_cuda_not_available)

    candidates: list[OnnxCudaGpuDetection] = [
        gpu for gpu in result.value if gpu.is_available and gpu.config is not None
    ]
    if not candidates:
        return err(T.choose_backend.onnx_cuda_not_available)

    config_groups: dict[tuple[Any, ...], list[OnnxCudaGpuDetection]] = {}
    for gpu in candidates:
        key = tuple(getattr(gpu.config, field.name) for field in fields(OnnxCudaConfig))
        config_groups.setdefault(key, []).append(gpu)

    if len(config_groups) == 1:
        return ok(candidates[0].config)

    options = [
        T.choose_backend.onnx_cuda_gpu_option.format(
            gpu_name=gpu.gpu_name,
            vram=format_vram(gpu.vram_mib),
            compute_cap=format_compute_cap(gpu.compute_capability),
            driver=format_driver(gpu.driver_version),
        )
        for gpu in candidates
    ]
    selected = choose(
        T=T,
        options=options,
        default_index=0,
        pre_text=T.choose_backend.onnx_cuda_gpu_pre_text,
    )
    if selected == -1:
        sys.exit(0)
    return ok(candidates[selected].config)
