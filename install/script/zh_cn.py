from types import SimpleNamespace as SN

choice = SN(
    exit="退出",
    default_marker=" (默认)",
    default_hint="按回车选择默认项",
    input_hint="请输入 -> ",
    invalid="输入无效，请重新输入。",
    defaulting="默认选择「{default}」。",
)


common = SN(
    interrupted="已中断，正在退出...",
    recover_ultralytics_failed="警告：恢复 Ultralytics 失败，将继续安装。",
    cleanup_failed="警告：删除 {path} 失败：{error}",
    pip_wheel_upgrade_failed="警告：pip & wheel 升级失败，将继续安装...",
)


ask_language = SN(
    pre_text="请选择语言：",
    options=["简体中文", "英语"],
    exit="退出",
    default_marker=" (默认)",
    default_hint="按回车选择默认项",
    input_hint="请输入",
    invalid="输入无效，请重新输入。",
)


main_menu = SN(
    pre_text="""
请选择：
""",
    options=["安装 HachimiDX", "重新安装推理后端"],
)


reinstall_backend = SN(
    pre_text="""
即将卸载并重新安装当前推理后端。
是否继续？
""",
    options=["是", "否"],
    abort="已取消，未做任何更改。",
    start_uninstall="正在卸载当前推理后端...",
    uninstall_done="推理后端已卸载。",
)


install = SN(
    start="开始安装 HachimiDX...",
    start_reinstall="正在重新安装推理后端...",
    done="HachimiDX 安装完成。",
    done_reinstall="推理后端重新安装完成。",
)


ffmpeg_encoder = SN(
    start="正在检测视频编码器...",
    success="检测完成。推荐使用的编码器：{encoder}",
    failed="警告：视频编码器检测失败：{reason}",
)


receipt = SN(
    write_failed="警告：安装信息保存失败：{reason}",
)


model_backend_reminder = SN(
    title="重要：请在应用内设置模型后端！",
    step1="1. 打开 HachimiDX，进入「应用设置」页面。",
    step2="2. 在「模型推理」分区中，把「模型后端」设置为「{backend}」。",
    step2_again="2. 在「模型推理」分区中，再次把「模型后端」设置为「{backend}」。",
    step3="3. 点击「检测」。",
    step4="4. 如果出现「转换模型」，点击并等待完成。",
    step4_again="4. 如果再次出现「转换模型」，点击并等待完成。",
    step5="5. 点击页面底部的「保存」。",
    footnote="完成以上步骤前，模型推理功能无法使用。",
)


open_hachimidx = SN(
    pre_text="是否立即启动 HachimiDX？",
    options=["是", "否"],
    launching="正在启动 HachimiDX...",
    not_found="未找到 HachimiDX.exe，启动失败。",
)


ask_use_pypi_mirror = SN(
    pre_text="""
PyPI 镜像可加速下载，是否启用？

仅在中国大陆推荐启用，其他地区不推荐。
""",
    options=["是", "否"],
)


choose_backend = SN(
    detect_start="正在检测所有推理后端和显卡...",
    summary_title="推理后端检测结果：",
    available="可用",
    unavailable="不可用",
    backend_status="{backend}：{status}",
    backend_reason="  原因：{reason}",
    gpu_status="  GPU {index}：{gpu_name}{details} —— {status}",
    gpu_unavailable="不可用：{reason}",
    nvidia_gpu_details="，显存 {vram} GB，SM {compute_cap}，驱动 {driver}",
    onnx_cpu_backend="ONNX CPU",
    trt_backend="TensorRT",
    onnx_cuda_backend="ONNX CUDA",
    onnx_dml_backend="ONNX DML",
    ncnn_backend="NCNN",
    no_available_gpu="没有可用的 GPU。",
    no_gpu_detected="没有检测到目标 GPU。",
    unknown_detection_error="检测失败。",
    detection_exception="{backend} 检测时发生异常：{error}",
    backend_pre_text="请选择要安装的推理后端：",
    backend_option="{backend}",
    backend_post_text="推荐安装 {backend}",
    backend_selection_failed="推理后端选择失败。",
    trt_not_available="未检测到可用 NVIDIA 显卡。",
    trt_selection_failed="TensorRT 显卡配置选择失败。",
    trt_gpu_pre_text="可用 NVIDIA 显卡的配置不同，请选择要使用的显卡：",
    trt_gpu_option="{gpu_name}，显存 {vram} GB，计算能力 {compute_cap}，驱动 {driver}",
    onnx_cuda_not_available="没有可用于 ONNX CUDA 的 NVIDIA 显卡。",
    onnx_cuda_selection_failed="ONNX CUDA 显卡配置选择失败。",
    onnx_cuda_gpu_pre_text="可用 NVIDIA 显卡的配置不同，请选择 ONNX CUDA 安装配置：",
    onnx_cuda_gpu_option="{gpu_name}，显存 {vram} GB，计算能力 {compute_cap}，驱动 {driver}",
)


pip_install = SN(
    mirror_names={
        "thu": "清华大学",
        "tencent": "腾讯云",
        "huawei": "华为云",
        "aliyun": "阿里云",
        "official": "官方源",
        "nju": "南京大学",
        "sjtu": "上海交大",
        "aliyun_pytorch": "阿里云 (PyTorch)",
        "pytorch_official": "PyTorch 官方源",
    },
    start="正在安装 {package_name}...",
    success="{package_name} 安装完成。",
    error="安装 {package_name} 失败：{e}",
    mirror_switching="镜像「{old}」失败，正在改用「{new}」重试...",
    mirror_exhausted="所有镜像均失败，{package_name} 未安装。",
)


legacy_trt = SN(
    unsupported_version="本安装器不支持 TensorRT {version}。",
    download_start="正在从 NVIDIA 下载 {filename}...",
    download_progress="已下载 {downloaded:.1f}/{total:.1f} MB（{percent:.1f}%）",
    download_progress_unknown="已下载 {downloaded:.1f} MB",
    download_failed="下载 TensorRT ZIP 失败：{e}",
    invalid_archive="下载的 TensorRT 文件不是有效的 ZIP 归档。",
    install_wheel="正在安装 TensorRT Python wheel：{filename}",
    remove_runtime_warning="警告：删除旧版 TensorRT 运行库失败。",
    remove_runtime_failed="删除旧版 TensorRT 运行库失败。",
    runtime_install_failed="部署 TensorRT DLL 失败：{e}",
    verify_success="TensorRT {version} 验证成功。",
    verify_failed="TensorRT 验证失败：{e}",
    success="TensorRT {version} 安装完成。",
    install_failed="安装旧版 TensorRT 失败：{e}",
)


detect_trt = SN(
    start="正在检测 TensorRT 是否可用...",
    gpu_detected_title="检测到 NVIDIA 显卡:",
    select_gpu_prompt="请选择要使用的显卡编号 (0, 1, 2, ...): ",
    select_gpu_try_again="  输入无效，请重新输入。",
    insufficient_memory="显卡的显存 {real_vram} GB 低于最低要求 {min_vram} GB，请更换显卡或使用其他后端。",
    low_compute_cap="显卡的计算能力 {compute_cap} 低于最低要求 {min_compute_cap}, 请升级显卡或使用其他后端。",
    invalid_driver_version="显卡的驱动版本 {driver_version} 低于最低要求 {min_driver_version}, 请升级显卡驱动或使用其他后端。",
)


detect_onnx_cuda = SN(
    low_compute_cap="显卡的计算能力 {compute_cap} 低于最低要求 {min_compute_cap}，请升级显卡或使用其他后端。",
    invalid_driver_version="显卡的驱动版本 {driver_version} 低于最低要求 {min_driver_version}，请升级显卡驱动或使用其他后端。",
)


detect_ncnn = SN(
    start="正在检测 NCNN 是否可用...",
    loader_unavailable="未找到系统 Vulkan Loader，请安装或升级显卡驱动。",
    api_unavailable="系统 Vulkan Loader 缺少必要的 Vulkan 1.0 API。",
    no_compute_gpu="未检测到具有 Vulkan 计算队列的独立或集成 GPU。",
    no_compute_queue="没有 Vulkan 计算队列。",
    check_failed="检测 Vulkan GPU 时发生错误。",
    gpu_detected_title="检测到可用于 NCNN 的 GPU:",
    gpu_info="{index}. {gpu_name}",
)


detect_dml = SN(
    start="正在检测 ONNX DML 所需的 DirectX 12 GPU...",
    loader_unavailable="未找到系统 DXGI 或 Direct3D 12 运行库，请更新 Windows 和显卡驱动。",
    api_unavailable="系统缺少所需的 DXGI 或 Direct3D 12 API。",
    no_d3d12_gpu="未检测到支持 Direct3D 12 Feature Level 12_0 的硬件 GPU，请更新显卡驱动或使用其他后端。",
    device_unavailable="无法创建支持 Direct3D 12 Feature Level 12_0 的设备。",
    check_failed="检测 DirectX 12 GPU 时发生错误。",
    gpu_detected_title="检测到可用于 ONNX DML 的 DirectX 12 GPU:",
    gpu_info="{index}. {gpu_name}",
)


modify_ultralytics_for_dml = SN(
    file_not_exist="目标文件不存在：{file}",
    modify_failed="替换文件失败：{e}",
)
