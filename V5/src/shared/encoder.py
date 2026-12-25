import subprocess
from pathlib import Path

from .op_result import OpResult, err, ok
from .receipt import Encoder


def detect_encoder(ffmpeg: Path, sample: Path) -> OpResult[Encoder]:
    """试编码一秒视频。按 Nvidia、Intel、CPU 的顺序返回首个可用编码器。"""
    for path in (ffmpeg, sample):
        if not path.is_file():
            return err(
                f"Missing file {path}",
                code="shared.file.not_found",
                path=path,
                error_raw=path,
            )

    # 每个编码器都可能单独失败。全部失败时再把每次尝试的原因交给调用方。
    failures = []
    for encoder, codec in (
        (Encoder.NVIDIA, "h264_nvenc"),
        (Encoder.INTEL, "h264_qsv"),
        (Encoder.CPU, "libx264"),
    ):
        # fmt: off
        cmd = [
            str(ffmpeg),
            "-nostdin",
            "-hide_banner",
            "-loglevel", "error",
            # input
            "-i", str(sample),
            # encode 1 sec
            "-t", "1",
            # encoder
            "-c:v", codec,
            # output to null
            "-f", "null",
            # output path placeholder
            "-",
        ]
        # fmt: on
        try:
            result = subprocess.run(cmd, check=False, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            failures.append((cmd, exc))
            continue

        if result.returncode == 0:
            return ok(encoder)
        failures.append((cmd, result.returncode, result.stderr))

    return err(
        "No working encoder found",
        code="shared.encoder.no_available_encoder",
        error_raw=failures,
    )
