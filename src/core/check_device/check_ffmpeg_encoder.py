from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

#: 每个编码器测试的固定超时（秒）。
PER_ENCODER_TIMEOUT_S = 20.0

#: 按优先级排列的编码器测试：(encoder_id, ffmpeg codec)。
ENCODER_TESTS: tuple[tuple[str, str], ...] = (
    ("Nvidia", "h264_nvenc"),
    ("Intel", "h264_qsv"),
)

#: 所有硬件编码器都不可用时，保底 cpu 软编
FALLBACK_RESULT = "CPU"


def _run_ffmpeg(
    ffmpeg_exe: Path,
    test_video: Path,
    codec: str,
    *,
    timeout_s: float = PER_ENCODER_TIMEOUT_S,
) -> bool:
    # fmt: off
    cmd = [
        str(ffmpeg_exe),
        "-hide_banner", "-loglevel", "error", "-i",
        str(test_video),
        "-t", "1",
        "-c:v", codec,
        "-f", "null",
        "-",
    ]
    # fmt: on

    try:
        completed = subprocess.run(
            cmd,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        return completed.returncode == 0
    except Exception:
        # 单个编码器测试失败不抛出，继续尝试下一个
        return False


def detect_encoder(
    ffmpeg_exe: Path,
    test_video: Path,
    *,
    result_module: Any,
) -> Any:
    """
    Args:
        ffmpeg_exe: ffmpeg 可执行文件路径
        test_video: 用于真实试编码的测试视频路径
        result_module: op_result.py

    Returns:
        OpResult[str] = Nvidia / Intel / CPU
    """

    if not ffmpeg_exe.is_file():
        message = f"[Error] FFmpeg exe not found: {ffmpeg_exe}"
        print(message)
        return result_module.err(message)

    if not test_video.is_file():
        message = f"[Error] Test video not found: {test_video}"
        print(message)
        return result_module.err(message)

    print("FFmpeg Encoder Detection")
    print(f"  FFmpeg exe: {ffmpeg_exe}")
    print(f"  Test video: {test_video}")
    print()
    # print("priority: Nvidia > Intel > CPU):")

    encoder = FALLBACK_RESULT
    for encoder_id, codec in ENCODER_TESTS:
        print(f"Testing {codec} ...", end=" ", flush=True)
        ok = _run_ffmpeg(ffmpeg_exe, test_video, codec)
        print("OK" if ok else "FAIL")
        if ok:
            encoder = encoder_id
            break

    print(f"-> Best encoder: {encoder}")
    return result_module.ok(encoder)
