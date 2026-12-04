from pathlib import Path

import cv2

from src.services import AppInfoManage, ModelInferenceManage, PathManage, SettingsManage

from .build_worker_cmd import build_cmd_head_python_exe
from .schemas.auto_rechart_config import AutoRechartConfig_Definition
from .schemas.auto_rechart_config import AutoRechartConfig_Definitions as AC_Defs
from .schemas.auto_rechart_model import AutoRechartModel
from .schemas.op_result import OpResult, err, ok
from .schemas.settings_config import SettingsConfig_Definitions as SC_Defs
from .tools import FFprobeInspect, show_confirm_dialog


def _try_unload_majdata_video_if_matches(target_path: Path) -> None:
    """如果目标路径正被 MajdataPage 播放器加载，则先卸载。"""
    try:
        from src.app.pages.majdata_page import MajdataPage

        MajdataPage.try_unload_video_if_matches(target_path)
    except Exception:
        return


def build_auto_rechart_cmd(data: AutoRechartModel) -> OpResult[list[str]]:
    """
    主入口: 构建 AutoRechart 命令行参数列表

    输入:
        data (AutoRechartModel)

    输出:
        OpResult[list[str]]: AutoRechart 命令行参数列表
    """

    try:
        cmd = build_cmd_head_python_exe(PathManage.AUTO_RECHART_WORKER_PATH)

        cmd.append("--app_version")
        cmd.append(AppInfoManage.get().version)

        std_video_path = None

        # 先判断 standardize 模组是否真的启用
        if data.is_standardize_enabled:
            # 检查输出路径
            res = _build_standardize_output_path(data)
            if not res.is_ok:
                return err("Failed to build standardize output path arg", inner=res)
            is_enable_standardize, temp_output, std_video_path = res.value
        else:
            is_enable_standardize = False

        # add common args
        cmd.append(f"--{AC_Defs.is_standardize_enabled.key}")
        cmd.append("true" if is_enable_standardize else "false")  # 此处不用 data 值判断
        cmd.append(f"--{AC_Defs.is_detect_enabled.key}")
        cmd.append("true" if data.is_detect_enabled else "false")
        cmd.append(f"--{AC_Defs.is_analyze_enabled.key}")
        cmd.append("true" if data.is_analyze_enabled else "false")

        # add standardize args
        if is_enable_standardize:
            cmd.extend(_parse_fields(data, "standardize"))
            # 额外添加 temp_output 参数
            cmd.append(f"--{AC_Defs.standardize_temp_output_path.key}")
            cmd.append(str(temp_output.resolve()))

        # add std_video_path args
        if std_video_path is None:
            filename = f"{data.selected_folder.name}_std.mp4"
            std_video_path = data.selected_folder / filename
            if not _is_video_already_standardized(std_video_path, data):
                return err(
                    f"Selected folder doesn't contain a valid standardized video, expect: {std_video_path}"
                )

        cmd.append(f"--{AC_Defs.std_video_path.key}")
        cmd.append(str(std_video_path.resolve()))

        # add detect args
        if data.is_detect_enabled:
            cmd.extend(_parse_fields(data, "detect"))
            # 额外添加 encoder 参数
            encoder_key = SC_Defs.ffmpeg_hw_encoder.key
            encoder_result = SettingsManage.get(encoder_key)
            if not encoder_result.is_ok:
                return err(
                    "Failed to build detect args: cannot get the encoder param",
                    inner=encoder_result,
                )
            encoder_value = str(encoder_result.value).strip()
            cmd.append(f"--{encoder_key}")
            cmd.append(encoder_value)

        # add analyze args
        if data.is_analyze_enabled:
            cmd.extend(_parse_fields(data, "analyze"))

        # add detect/analyze shared args
        if data.is_detect_enabled or data.is_analyze_enabled:
            res = _build_inference_args()
            if not res.is_ok:
                return err("Failed to build inference args", inner=res)
            cmd.extend(res.value)

        return ok(cmd)

    except Exception as e:
        return err("Unexpected error in build_auto_rechart_cmd", e)


def _parse_fields(data: AutoRechartModel, group: str) -> list[str]:
    """
    通用字段解析函数，根据字段定义自动构建命令行参数列表
    """
    args = []

    for definition in vars(AC_Defs).values():
        if not isinstance(definition, AutoRechartConfig_Definition):
            continue

        if definition.group != group:
            continue

        value = getattr(data, definition.key)
        if value is None:
            continue

        arg_key = f"--{definition.key}"
        if definition.type == "bool":
            arg_value = "true" if value else "false"
        elif definition.type == "enum":
            arg_value = value.value
        else:
            arg_value = str(value)

        args.append(arg_key)
        args.append(arg_value)

    return args


def _build_standardize_output_path(
    data: AutoRechartModel,
) -> OpResult[tuple[bool, list]]:
    """构建并检查标准化模块的输出路径参数，返回 OpResult: (是否启用标准化模块, temp_output, final_output)"""

    try:
        # 构建 temp output path
        output_filename = f"{data.song_name}_std.mp4"
        standardize_temp_output_path = PathManage.TEMP_DIR / output_filename
        # 如果已存在，删除
        if standardize_temp_output_path.exists():
            try:
                standardize_temp_output_path.unlink()
            except Exception as e:
                return err(
                    f"Failed to delete existing temp standardized video: {standardize_temp_output_path}",
                    e,
                )

        # 构建 standardize_final_output_path
        output_dir = data.standardize_input_video_path.parent
        standardize_final_output_path = output_dir / data.song_name / output_filename

        if _use_existing_standardized_video(standardize_final_output_path, data):
            # 如果使用已有视频，禁用标准化模块
            return ok(
                (False, standardize_temp_output_path, standardize_final_output_path)
            )
        else:
            # 如果不用已有视频，启用标准化模块
            return ok(
                (True, standardize_temp_output_path, standardize_final_output_path)
            )

    except Exception as e:
        return err("Unexpected error in _build_standardize_output_path", e)


def _use_existing_standardized_video(file_path, data) -> bool:

    # 检查该视频是否有效
    if _is_video_already_standardized(file_path, data):
        # 询问用户是否删除
        is_delete = show_confirm_dialog(
            title="Auto Rechart",
            prompt_text=(
                f"Standardized video already exists:\n\n{file_path}\n\n"
                f"Confirm: Delete it and generate a new one.\n"
                f"Cancel: Disable the standardize module and use the existing standardized video directly."
            ),
        )
        if is_delete:
            # 用户选择删除文件
            try:
                _try_unload_majdata_video_if_matches(file_path)
                file_path.unlink()
            except Exception as e:
                print(f'Failed to delete "{file_path}": {e}')
            # 视为不使用已有文件
            return False
        else:
            # 用户选择不删除
            print("Standardized module will be disabled.")
            print(f"Using existing standardized video: {file_path}")
            # 视为使用已有文件
            return True

    # 视为不使用已有文件
    if file_path.exists() and file_path.is_file():
        try:
            file_path.unlink()
        except Exception as e:
            print(f'Failed to delete "{file_path}": {e}')

    return False


def _is_video_already_standardized(video_path: Path, data: AutoRechartModel) -> bool:

    if not video_path.exists() or not video_path.is_file():
        return False

    # 获取视频数据
    try:
        cap = cv2.VideoCapture(str(video_path))
        video_width = round(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        video_height = round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
    except Exception as e:
        print(f"Failed to read video file: {video_path}, error: {e}")
        return False

    # 检查分辨率
    if video_width != data.target_res or video_height != data.target_res:
        print(
            f"video resolution mismatch, expect {data.target_res}x{data.target_res}, got {video_width}x{video_height}."
        )
        return False

    # 计算时长
    set_duration = data.duration is not None and data.duration != 0
    if not set_duration:
        return True  # 如果没有设置时长，就不检查时长

    set_start = data.start_sec is not None and data.start_sec != 0
    set_end = data.end_sec is not None and data.end_sec != 0
    if set_start and set_end:
        expect_duration = data.end_sec - data.start_sec
    elif set_start and not set_end:
        expect_duration = data.duration - data.start_sec
    elif not set_start and set_end:
        expect_duration = data.end_sec
    else:
        expect_duration = data.duration

    # 使用 FFprobe 获取视频时长
    res = FFprobeInspect.inspect_media(str(video_path))
    if not res.is_ok:
        print(f"Failed to inspect video by ffprobe: {res.error_msg}")
        return False
    try:
        _aaa = float(res.value.duration)
        if _aaa <= 0:
            print(f"Invalid video duration from ffprobe: {_aaa}")
            return False
    except Exception as e:
        print(f"Failed to parse video duration: {res.value.duration}. Error: {e}")
        return False
    video_duration = float(res.value.duration)

    # 允许时长相差半秒
    if abs(video_duration - expect_duration) > 0.5:
        print(
            f"video duration mismatch, expect {expect_duration}s, got {video_duration}s."
        )
        return False

    return True


def _build_inference_args() -> OpResult[list[str]]:
    setting_keys = (
        SC_Defs.model_backend.key,
        SC_Defs.inference_device.key,
        SC_Defs.inference_device_half.key,
        SC_Defs.predict_batch_size_detect_obb.key,
        SC_Defs.predict_batch_size_classify.key,
        SC_Defs.predict_batch_size_touch_hold.key,
    )
    settings_result = SettingsManage.get_many(setting_keys)
    if not settings_result.is_ok:
        return err("Failed to read inference settings", inner=settings_result)
    settings = settings_result.value

    raw_model_backend = settings[SC_Defs.model_backend.key]
    raw_inference_device = settings[SC_Defs.inference_device.key]
    inference_device_half = settings[SC_Defs.inference_device_half.key]

    # 推理后端/设备可能是 None，需检查
    model_backend = (
        str(raw_model_backend).strip() if raw_model_backend is not None else ""
    )
    if not model_backend:
        return err("未选择推理后端，请先在设置页选择后端并完成检查")

    inference_device = (
        str(raw_inference_device).strip() if raw_inference_device is not None else ""
    )
    if not inference_device:
        return err("未选择推理设备，请先在设置页完成检查")

    if not ModelInferenceManage.is_inference_device_supported_by_backend(
        model_backend,
        inference_device,
    ):
        return err(
            f"Invalid inference_device '{inference_device}' for backend '{model_backend}'"
        )
    normalized_device = ModelInferenceManage.normalize_inference_device_for_backend(
        model_backend,
        inference_device,
    )
    runtime_device = ModelInferenceManage.get_runtime_inference_device(
        model_backend,
        normalized_device,
    )

    model_result = ModelInferenceManage.inspect(
        model_backend,
        device_half=inference_device_half,
    )
    if not model_result.is_ok:
        return err(
            f"Failed to validate models for backend: {model_backend}",
            inner=model_result,
        )
    if not model_result.value.is_usable:
        return err(
            f"Models are not usable for backend '{model_backend}': "
            f"{model_result.value.status}"
        )
    if type(model_result.value.half) is not bool:
        return err(f"Failed to read model precision for backend '{model_backend}'")

    batch_keys = (
        SC_Defs.predict_batch_size_detect_obb.key,
        SC_Defs.predict_batch_size_classify.key,
        SC_Defs.predict_batch_size_touch_hold.key,
    )
    for key in batch_keys:
        value = settings[key]
        if type(value) is not int or value <= 0:
            return err(f"{key} must be a positive integer, got {value}")

    cmd = [
        f"--{SC_Defs.model_backend.key}",
        model_backend,
        f"--{SC_Defs.inference_device.key}",
        runtime_device,
        "--half",
        "true" if model_result.value.half else "false",
    ]
    if model_backend == "ONNX DML":
        directml_device_index = ModelInferenceManage.get_directml_device_index(
            normalized_device
        )
        if directml_device_index is None:
            return err(f"Invalid ONNX DML device: '{normalized_device}'")
        cmd.extend(["--directml_device_index", str(directml_device_index)])

    for key in batch_keys:
        cmd.extend([f"--{key}", str(settings[key])])
    return ok(cmd)
