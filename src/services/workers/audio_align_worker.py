import io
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


# 显式指定 audioread ffmpeg 的绝对路径，并刷新后端缓存
import audioread

from src.services import I18nManage, PathManage

_ffmpeg_exe = str(PathManage.FFMPEG_EXE_PATH)
if _ffmpeg_exe not in audioread.ffdec.COMMANDS:
    audioread.ffdec.COMMANDS = (_ffmpeg_exe,) + audioread.ffdec.COMMANDS
audioread.available_backends(flush_cache=True)

# worker 子进程没有经过 I18nManage.init(), 这里按父进程传入的 locale 环境变量初始化
I18nManage.init_headless()


from src.core.audio.align_audio import main as align_audio_main
from src.core.audio.detect_click_start import main as detect_click_start_main
from src.core.audio.draw_audio_wave import main as draw_audio_wave_main
from src.core.schemas.op_result import OpResult, err, ok, print_op_result
from src.core.tools import extract_worker_result_path, write_worker_result


def _emit(result_path: Path | None, result: OpResult) -> bool:
    """写入结果文件（如果主程序要求），并返回 worker 的退出码语义。"""

    if result_path is not None:
        written = write_worker_result(result_path, result)
        if not written.is_ok:
            print(f"[AUDIO_ALIGN_WORKER] [ERROR] {written.error_msg}")
            if written.error_raw:
                print(f"[AUDIO_ALIGN_WORKER] [DETAIL] {written.error_raw}")
    return result.is_ok


def _build_offset_value(offset_ms: float, mode: str) -> dict:
    """按 UI 的符号约定构造 offset 结果。

    UI 约定与旧 stdout 文本一致：delay 为正，trim 为负，aligned 为 0。
    偏移绝对值小于 10ms 视为已对齐。
    """

    if abs(offset_ms) < 10:
        return {
            "mode": mode,
            "action": "aligned",
            "offset_sec": 0.0,
            "offset_ms": 0.0,
        }

    if offset_ms > 0:
        action = "delay"
    else:
        action = "trim"
    return {
        "mode": mode,
        "action": action,
        "offset_sec": offset_ms / 1000.0,
        "offset_ms": offset_ms,
    }


def main(args: list[str], result_path: Path | None) -> bool:
    """
    1. 先调用 detect_click_start_main 检测启动拍时间
    2. 再调用 align_audio_main 计算对齐结果
    3. 最后调用 draw_audio_wave_main 绘制波形图

    输入:
        - is_simply_align (str): 是否仅对齐，"true" / "false"
        - reference_file (str): 基准文件路径（包含完整启动拍）
        - target_file (str): 待对齐文件路径
        - bpm (float): 启动拍的BPM值
        - click_count (int): 启动拍数量
        - click_start_time (float): 启动拍在 reference_file 中大致开始时间（秒）

    输出（写入 --result-json 文件）:
        - offset_sec (float): 目标文件的偏移值
                             正值: 目标比基准文件更早，需要向后移动 (加延迟)
                             负值: 目标比基准文件更晚，需要向前移动 (减延迟)
        - action (str): "delay" / "trim" / "aligned"
    """

    try:
        # parse args
        is_simply_align = args[0]
        reference_file = args[1]
        target_file = args[2]

        if is_simply_align.strip().lower() == "false":
            if len(args) < 6:
                print("Not enough args for non-simply align mode, exiting.")
                return _emit(
                    result_path, err("Not enough args for non-simply align mode")
                )
            bpm = float(args[3])
            click_count = int(args[4])
            click_start_time = float(args[5])

        print("    Calculating...", end="\r")

        # 1. 调用 align_audio 分析文件对齐
        res = align_audio_main(reference_file, target_file)
        if not res.is_ok:
            # 特例: NoBackendError 仅打印 msg
            if res.error_msg.startswith("NoBackendError"):
                print(f"[AUDIO_ALIGN_WORKER] [ERROR] {res.error_msg}")
            else:
                print("[AUDIO_ALIGN_WORKER] [ERROR] Error in align_audio")
                print(print_op_result(res))
            return _emit(result_path, res)

        target_match_offset = res.value["offset_ms"]
        reference_audio = res.value["reference_audio"]
        target_audio = res.value["target_audio"]

        # 不执行后续动作了
        if is_simply_align.strip().lower() == "true":
            if abs(target_match_offset) < 10:
                print("Audio files are perfectly aligned (offset < 0.01 sec)")
            elif target_match_offset > 0:
                print(f"Target file needs delay {target_match_offset / 1000:.3f} sec")
            else:
                print(
                    f"Target file needs trim {abs(target_match_offset) / 1000:.3f} sec"
                )
            return _emit(
                result_path,
                ok(_build_offset_value(float(target_match_offset), "simply")),
            )

        # 2. 调用 detect_click_start 分析启动拍时间
        res = detect_click_start_main(
            reference_file, bpm, click_count, click_start_time
        )
        if not res.is_ok:
            print("[AUDIO_ALIGN_WORKER] [ERROR] Error in detect_click_start")
            print(print_op_result(res))
            return _emit(result_path, res)

        template_match_offset = res.value["match_time"]
        generated_click_template_audio = res.value["generated_click_template_audio"]
        graph_range_start = res.value["graph_range_start"]
        graph_range_end = res.value["graph_range_end"]

        # 3. 计算最终结果
        final_offset = template_match_offset - target_match_offset

        if abs(final_offset) < 10:
            print("Audio files are perfectly aligned (offset < 0.01 sec)")
        elif final_offset > 0:
            print(f"Target file needs trim {final_offset / 1000:.3f} sec")
        else:
            print(f"Target file needs delay {abs(final_offset) / 1000:.3f} sec")

        # 4. 生成音频波形图
        res = draw_audio_wave_main(
            reference_audio,
            generated_click_template_audio,
            target_audio,
            template_match_offset,
            target_match_offset,
            graph_range_start,
            graph_range_end,
        )
        if not res.is_ok:
            print("[AUDIO_ALIGN_WORKER] [ERROR] Error in draw_audio_wave")
            print(print_op_result(res))
            return _emit(result_path, res)

        return _emit(
            result_path,
            ok(
                {
                    # UI 的符号约定与旧 stdout 文本一致: final_offset > 0 表示 trim
                    **_build_offset_value(-float(final_offset), "full"),
                    "target_match_offset_ms": target_match_offset,
                    "template_match_offset_ms": template_match_offset,
                    "final_offset_ms": final_offset,
                }
            ),
        )

    except Exception as e:
        print(f"Error in drawing audio wave: {e}")
        traceback.print_exc()
        return _emit(
            result_path,
            err("Unexpected error in audio_align_worker", error_raw=e),
        )


if __name__ == "__main__":
    # 至少要 root + 3 个业务参数（is_simply_align, reference_file, target_file）
    parsed = extract_worker_result_path(sys.argv[2:])
    if not parsed.is_ok:
        print(f"[AUDIO_ALIGN_WORKER] [ERROR] {parsed.error_msg}")
        if parsed.error_raw:
            print(f"[AUDIO_ALIGN_WORKER] [DETAIL] {parsed.error_raw}")
        sys.exit(1)

    worker_args, worker_result_path = parsed.value
    if len(worker_args) < 3:
        print(
            "plz provide root, is_simply_align, reference_file, "
            "(target_file, bpm, click_count, click_start_time), exiting."
        )
        if worker_result_path is not None:
            written = write_worker_result(
                worker_result_path, err("Not enough args for audio_align_worker")
            )
            if not written.is_ok:
                print(f"[AUDIO_ALIGN_WORKER] [ERROR] {written.error_msg}")
                if written.error_raw:
                    print(f"[AUDIO_ALIGN_WORKER] [DETAIL] {written.error_raw}")
        sys.exit(1)

    worker_ok = main(worker_args, worker_result_path)
    sys.exit(0 if worker_ok else 1)
