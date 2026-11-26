import io
import sys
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
from src.services import PathManage


def main():

    result = detect_encoder(
        PathManage.FFMPEG_EXE_PATH,
        PathManage.TEST_H264_PATH,
        result_module=op_result,
    )
    if not result.is_ok:
        sys.exit(1)

    print()
    print(f"FFMPEG_ENCODER_RESULT:{result.value}")
    sys.exit(0)


if __name__ == "__main__":
    main()
