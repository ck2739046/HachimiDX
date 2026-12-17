import subprocess
from pathlib import Path

from .op_result import OpResult, err, ok
from .receipt import Encoder


def detect_encoder(ffmpeg: Path, sample: Path) -> OpResult[Encoder]:
    for path in (ffmpeg, sample):
        if not path.is_file():
            return err(
                f"Missing file {path}", code="missing", path=path, error_raw=path
            )
    failures = []
    for encoder, codec in (
        (Encoder.NVIDIA, "h264_nvenc"),
        (Encoder.INTEL, "h264_qsv"),
        (Encoder.CPU, "libx264"),
    ):
        cmd = [
            str(ffmpeg),
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(sample),
            "-t",
            "1",
            "-c:v",
            codec,
            "-f",
            "null",
            "-",
        ]
        try:
            result = subprocess.run(cmd, check=False, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            failures.append((cmd, exc))
            continue
        if result.returncode == 0:
            return ok(encoder)
        failures.append((cmd, result.returncode, result.stderr))
    return err("No working encoder found", code="encoder_failed", error_raw=failures)
