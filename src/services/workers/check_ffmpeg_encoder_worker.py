import io
import sys
import traceback
from pathlib import Path

sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", write_through=True
)
sys.stderr = io.TextIOWrapper(
    sys.stderr.buffer, encoding="utf-8", errors="replace", write_through=True
)


if len(sys.argv) <= 1:
    print("No root args provided. Exiting.")
    sys.exit(1)

root = str(Path(sys.argv[1]).resolve())
if root not in sys.path:
    sys.path.insert(0, root)

from src.core.check_device.check_ffmpeg_encoder import detect_encoder
from src.core.schemas import op_result
from src.core.tools import extract_worker_result_path, write_worker_result
from src.services import PathManage


def main():

    # 该 worker 的参数只有 --result-json（如果主程序要求回传结果）
    parsed = extract_worker_result_path(sys.argv[2:])
    if not parsed.is_ok:
        print(f"[FFMPEG_ENCODER_WORKER] [ERROR] {parsed.error_msg}")
        if parsed.error_raw:
            print(f"[FFMPEG_ENCODER_WORKER] [DETAIL] {parsed.error_raw}")
        sys.exit(1)
    _args, result_path = parsed.value

    try:
        result = detect_encoder(
            PathManage.FFMPEG_EXE_PATH,
            PathManage.TEST_H264_PATH,
            result_module=op_result,
        )
    except Exception as exc:
        traceback.print_exc()
        result = op_result.err(
            "Unexpected error while detecting ffmpeg encoder", error_raw=exc
        )

    if result_path is not None:
        written = write_worker_result(result_path, result)
        if not written.is_ok:
            print(f"[FFMPEG_ENCODER_WORKER] [ERROR] {written.error_msg}")
            if written.error_raw:
                print(f"[FFMPEG_ENCODER_WORKER] [DETAIL] {written.error_raw}")

    if not result.is_ok:
        print(f"[FFMPEG_ENCODER_WORKER] [ERROR] {result.error_msg}")
        sys.exit(1)

    print()
    print(f"Detected encoder: {result.value}")
    sys.exit(0)


if __name__ == "__main__":
    main()
