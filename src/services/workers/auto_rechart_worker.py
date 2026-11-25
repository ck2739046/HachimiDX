import io
import os
import sys
import traceback
from pathlib import Path

# 解决 Windows 控制台 Unicode 编码问题
sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", write_through=True
)
sys.stderr = io.TextIOWrapper(
    sys.stderr.buffer, encoding="utf-8", errors="replace", write_through=True
)


if len(sys.argv) <= 1:
    print("No root args provided. Exiting.")
    sys.exit(1)

# 第一个参数是项目根目录
# 确保能正确使用间接导入
root = str(Path(sys.argv[1]).resolve())
if root not in sys.path:
    sys.path.insert(0, root)

# 2026.03.20

import i18n

# see https://github.com/pytorch/pytorch/issues/166628
# 当前最新版 pytorch + pyqt6 在一起使用时有问题
# 如果 pyqt6 比 torch 先导入，会产生 winerror1114 (dll加载失败)
# 解决方法是先导入 torch 再导入 pyqt6
import torch  # noqa: F401

from src.core.auto_rechart.analyze.main import main as analyze_main
from src.core.auto_rechart.detect.main import main as detect_main
from src.core.auto_rechart.standardize.main import main as standardize_main
from src.core.auto_rechart.tool import install_ort_cpu_thread_tuning
from src.core.schemas.media_config import MediaType
from src.core.schemas.op_result import print_op_result
from src.core.tools import redirect_native_stderr
from src.services import I18nManage, PathManage

# worker 子进程没有经过 I18nManage.init(), 这里按父进程传入的 locale 环境变量初始化
I18nManage.init_headless()


def _as_bool(raw: str) -> bool:
    text = str(raw).strip().lower()
    if text == "true":
        return True
    elif text == "false":
        return False
    else:
        raise ValueError(f"Invalid bool value: {raw}")


def _fail(message: str) -> bool:
    print(f"[AUTO_RECHART_WORKER][ERROR] {message}")
    return False


def _get_cfg(cfg: dict[str, str], key: str, parser=None):
    raw = cfg.get(key)
    if raw is None:
        return None
    if parser is None:
        return raw
    return parser(raw)


def main(args: list[str]) -> bool:
    try:
        # --key value 成对输入
        cfg = {args[i][2:]: args[i + 1] for i in range(0, len(args), 2)}

        app_version = _get_cfg(cfg, "app_version")
        if not app_version:
            return _fail("Missing --app_version parameter.")

        is_standardize_enabled = _as_bool(cfg["is_standardize_enabled"])
        is_detect_enabled = _as_bool(cfg["is_detect_enabled"])
        is_analyze_enabled = _as_bool(cfg["is_analyze_enabled"])
        std_video_path = _get_cfg(cfg, "std_video_path", Path)

        model_paths = None
        inference_device = None
        if is_detect_enabled or is_analyze_enabled:
            model_backend = cfg["model_backend"]
            inference_device = cfg["inference_device"]
            _half = _as_bool(cfg["half"])
            if model_backend == "ONNX CPU":
                # 关闭线程空转，避免推理进程抢 cpu 核（仅 ONNX CPU）
                install_ort_cpu_thread_tuning()
            if model_backend == "ONNX DML":
                directml_device_index = int(cfg["directml_device_index"])
                os.environ["HACHIMIDX_DML_DEVICE_ID"] = str(directml_device_index)
                print(
                    i18n.t(
                        "auto_rechart_worker.notice_dml_device",
                        index=directml_device_index,
                    )
                )
            else:
                os.environ.pop("HACHIMIDX_DML_DEVICE_ID", None)
            model_paths_result = PathManage.resolve_model_paths(model_backend, _half)
            if not model_paths_result.is_ok:
                return _fail(print_op_result(model_paths_result))
            model_paths = model_paths_result.value.paths
            _half = model_paths_result.value.half

        if is_standardize_enabled:
            result = standardize_main(
                input_video=_get_cfg(cfg, "standardize_input_video_path", Path),
                temp_output_path=_get_cfg(cfg, "standardize_temp_output_path", Path),
                final_output_path=std_video_path,
                video_mode=_get_cfg(cfg, "video_mode"),
                media_type=_get_cfg(cfg, "media_type", MediaType),
                duration=_get_cfg(cfg, "duration", float),
                start_sec=_get_cfg(cfg, "start_sec", float),
                end_sec=_get_cfg(cfg, "end_sec", float),
                need_screen_rectification=_get_cfg(
                    cfg, "need_screen_rectification", _as_bool
                ),
                target_res=_get_cfg(cfg, "target_res", int),
                ui_scale=_get_cfg(cfg, "ui_scale", int),
            )
            if not result.is_ok:
                return _fail(print_op_result(result))

        if is_detect_enabled:
            result = detect_main(
                std_video_path=std_video_path,
                batch_detect=_get_cfg(cfg, "predict_batch_size_detect_obb", int),
                batch_cls=_get_cfg(cfg, "predict_batch_size_classify", int),
                inference_device=inference_device,
                detect_model_path=model_paths.detect,
                obb_model_path=model_paths.obb,
                cls_ex_model_path=model_paths.cls_ex,
                cls_break_model_path=model_paths.cls_break,
                model_backend=model_backend,
                video_encoder=_get_cfg(cfg, "ffmpeg_hw_encoder") or "CPU",
                half=_half,
                skip_detect=_get_cfg(cfg, "skip_detect", _as_bool),
                skip_cls=_get_cfg(cfg, "skip_cls", _as_bool),
                skip_export_tracked_video=_get_cfg(
                    cfg, "skip_export_tracked_video", _as_bool
                ),
                # enable_reid=_get_cfg(cfg, "enable_reid", _as_bool),
            )
            if not result.is_ok:
                return _fail(print_op_result(result))

        if is_analyze_enabled:
            result = analyze_main(
                std_video_path=std_video_path,
                static_bpm=_get_cfg(cfg, "bpm", float),
                bpm_config=_get_cfg(cfg, "bpm_config", Path),
                is_big_touch=_get_cfg(cfg, "is_big_touch", _as_bool),
                chart_lv=_get_cfg(cfg, "chart_lv", int),
                base_denominator=_get_cfg(cfg, "base_denominator", int),
                duration_denominator=_get_cfg(cfg, "duration_denominator", int),
                inference_device=inference_device,
                half=_half,
                batch_touch_hold=_get_cfg(cfg, "predict_batch_size_touch_hold", int),
                touch_hold_model_path=model_paths.touch_hold,
                batch_cls=_get_cfg(cfg, "predict_batch_size_classify", int),
                cls_break_model_path=model_paths.cls_break,
                cls_ex_model_path=model_paths.cls_ex,
                app_version=app_version,
            )
            if not result.is_ok:
                return _fail(print_op_result(result))

        return True

    except Exception:
        return _fail(traceback.format_exc())


if __name__ == "__main__":
    # 各个模型推理都在本进程内执行, 原生日志走同一条 stderr。
    # 分成私有管道转发, 否则原生日志的 \r\n 行尾会被日志组件当成进度行, 覆盖掉进度显示。
    native_stderr = redirect_native_stderr("auto_rechart")

    # 跳过第一个参数（脚本路径）和第二个参数（root路径）
    result = main(sys.argv[2:])

    # 关掉写端让读线程收到 EOF, 把管道里剩余的原生日志吐完
    native_stderr.close()
    sys.exit(0 if result else 1)
