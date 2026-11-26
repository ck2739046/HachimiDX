from types import SimpleNamespace as SN

choice = SN(
    exit="Exit",
    default_marker=" (Default)",
    default_hint="Press Enter for default",
    input_hint="Please input -> ",
    invalid="Invalid input. Please try again.",
    defaulting='Defaulting to "{default}".',
)


common = SN(
    interrupted="Interrupted. Exiting...",
    recover_ultralytics_failed="Warning: Failed to restore Ultralytics. Continuing...",
    cleanup_failed="Warning: Failed to remove {path}: {error}",
    pip_wheel_upgrade_failed="Warning: Failed to upgrade pip & wheel; continuing installation...",
)


ask_language = SN(
    pre_text="Please select your language:",
    options=["Simplified Chinese", "English"],
    exit="Exit",
    default_marker=" (Default)",
    default_hint="Press Enter for default",
    input_hint="Please input",
    invalid="Invalid input. Please try again.",
)


main_menu = SN(
    pre_text="Please select:",
    options=["Install HachimiDX", "Reinstall inference backend"],
)


reinstall_backend = SN(
    pre_text="""
The installed inference backend will be removed and reinstalled.
Continue?
""",
    options=["Yes", "No"],
    abort="Canceled. No changes were made.",
    start_uninstall="Uninstalling the current inference backend...",
    uninstall_done="Backend uninstalled.",
)


install = SN(
    start="Starting HachimiDX installation...",
    start_reinstall="Reinstalling inference backend...",
    done="HachimiDX installation completed.",
    done_reinstall="Inference backend reinstalled.",
)


ffmpeg_encoder = SN(
    start="Detecting video encoder...",
    success="Detection completed. Recommended encoder: {encoder}",
    failed="Warning: Failed to detect video encoder: {reason}",
)


receipt = SN(
    write_failed="Warning: Failed to save installation info: {reason}",
)


model_backend_reminder = SN(
    title="IMPORTANT: Set up the model backend in the app!",
    step1='1. Open HachimiDX and go to the "Settings" page.',
    step2='2. Under "Model Inference", set "Model Backend" to "{backend}".',
    step2_again='2. Under "Model Inference", set "Model Backend" to "{backend}" again.',
    step3='3. Click "Check".',
    step4='4. If "Convert Model" appears, click it and wait for it to finish.',
    step4_again='4. If "Convert Model" appears again, click it and wait for it to finish.',
    step5='5. Click "Save" at the bottom of the page.',
    footnote="Model inference will not work until these steps are complete.",
)


open_hachimidx = SN(
    pre_text="Launch HachimiDX now?",
    options=["Yes", "No"],
    launching="Launching HachimiDX...",
    not_found="HachimiDX.exe not found. Launch failed.",
)


ask_use_pypi_mirror = SN(
    pre_text="""
PyPI mirrors speed up downloads. Enable?

Recommended only in mainland China; not recommended elsewhere.
""",
    options=["Yes", "No"],
)


choose_backend = SN(
    detect_start="Detecting inference backends and GPUs...",
    summary_title="Inference backend detection results:",
    reason="Reason: {reason}",
    unknown_reason="Unknown reason.",
    unknown_cpu="unknown CPU",
    nvidia_info_failed="Failed to read NVIDIA GPU information.",
    onnx_cpu_backend="ONNX CPU",
    trt_backend="TensorRT",
    onnx_cuda_backend="ONNX CUDA",
    onnx_dml_backend="ONNX DML",
    ncnn_backend="NCNN",
    no_gpu_detected="No GPU was detected.",
    unknown_detection_error="Detection failed.",
    detection_exception="Failed to check {backend}: {error}",
    backend_pre_text="Select the inference backend to install:",
    backend_option="{backend}",
    backend_post_text="Recommended: {backend}",
    trt_not_available="No usable NVIDIA GPU was detected.",
    trt_selection_failed="Failed to select the TensorRT GPU configuration.",
    trt_gpu_pre_text="The usable NVIDIA GPUs have different configurations. Select a GPU to use:",
    trt_gpu_option="{gpu_name}, VRAM {vram} GB, compute capability {compute_cap}, driver {driver}",
    onnx_cuda_not_available="No NVIDIA GPU is available for ONNX CUDA.",
    onnx_cuda_selection_failed="Failed to select the ONNX CUDA GPU configuration.",
    onnx_cuda_gpu_pre_text="The usable NVIDIA GPUs have different configurations. Select an ONNX CUDA configuration:",
    onnx_cuda_gpu_option="{gpu_name}, VRAM {vram} GB, compute capability {compute_cap}, driver {driver}",
)


pip_install = SN(
    mirror_names={
        "thu": "THU Mirror",
        "tencent": "Tencent Cloud",
        "huawei": "Huawei Cloud",
        "aliyun": "Alibaba Cloud",
        "official": "Official PyPI",
        "nju": "NJU Mirror",
        "sjtu": "SJTU Mirror",
        "aliyun_pytorch": "Alibaba Cloud (PyTorch)",
        "pytorch_official": "Official PyTorch",
    },
    start="Installing {package_name}...",
    success="{package_name} installed.",
    error="Failed to install {package_name}: {e}",
    mirror_switching='Mirror "{old}" failed; trying "{new}"...',
    mirror_exhausted="All mirrors failed; {package_name} was not installed.",
)


legacy_trt = SN(
    unsupported_version="This installer does not support TensorRT {version}.",
    download_start="Downloading {filename} from NVIDIA...",
    download_progress="Downloaded {downloaded:.1f}/{total:.1f} MB ({percent:.1f}%)",
    download_progress_unknown="Downloaded {downloaded:.1f} MB",
    download_failed="Failed to download the TensorRT ZIP: {e}",
    invalid_archive="The downloaded TensorRT file is not a valid ZIP archive.",
    install_wheel="Installing TensorRT Python wheel: {filename}",
    remove_runtime_warning="Warning: Failed to remove the legacy TensorRT runtime.",
    remove_runtime_failed="Failed to remove the legacy TensorRT runtime.",
    runtime_install_failed="Failed to deploy TensorRT DLLs: {e}",
    verify_success="TensorRT {version} verified successfully.",
    verify_failed="TensorRT verification failed: {e}",
    success="TensorRT {version} installed.",
    install_failed="Failed to install legacy TensorRT: {e}",
)


detect_trt = SN(
    nvidia_info_failed="Failed to read NVIDIA GPU information.",
    gpu_list_empty="NVIDIA GPU detection returned no data.",
    insufficient_memory="GPU VRAM is {real_vram} GB, below the required {min_vram} GB. Use another GPU or backend.",
    low_compute_cap="GPU compute capability {compute_cap} is below the required {min_compute_cap}. Upgrade the GPU or use another backend.",
    invalid_driver_version="GPU driver version {driver_version} is below the required {min_driver_version}. Upgrade the GPU driver or use another backend.",
)


detect_onnx_cuda = SN(
    low_compute_cap="GPU compute capability {compute_cap} is below the required {min_compute_cap}. Upgrade the GPU or use another backend.",
    invalid_driver_version="GPU driver version {driver_version} is below the required {min_driver_version}. Upgrade the GPU driver or use another backend.",
)


detect_ncnn = SN(
    loader_unavailable="The system Vulkan Loader was not found. Install or update the GPU driver.",
    api_unavailable="The system Vulkan Loader does not support the required Vulkan 1.0 API.",
    no_compute_gpu="No integrated or discrete GPU supports Vulkan compute.",
    no_compute_queue="The GPU has no Vulkan compute queue.",
    check_failed="Failed to check Vulkan GPUs.",
)


detect_dml = SN(
    loader_unavailable="The system DXGI or Direct3D 12 runtime was not found. Update Windows and the GPU driver.",
    api_unavailable="The system does not support the required DXGI or Direct3D 12 API.",
    device_unavailable="Failed to create a Direct3D 12 device with Feature Level 12_0.",
    check_failed="Failed to check DirectX 12 GPUs.",
)


modify_ultralytics_for_dml = SN(
    file_not_exist="Target file not found: {file}",
    modify_failed="Failed to replace files: {e}",
)
