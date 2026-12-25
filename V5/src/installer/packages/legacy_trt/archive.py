import shutil
import zipfile
from pathlib import Path, PurePosixPath

from shared.op_result import OpResult, err, ok

# Python 包使用三段版本号，NVIDIA 压缩包和 DLL 目录使用四段版本号。
VERSION = "8.6.1"
ARCHIVE = "8.6.1.6"
WHEEL = f"tensorrt-{VERSION}-cp311-none-win_amd64.whl"
URL = (
    "https://developer.nvidia.com/downloads/compute/machine-learning/"
    f"tensorrt/secure/{VERSION}/zip/TensorRT-{ARCHIVE}.Windows10.x86_64.cuda-11.8.zip"
)


def extract(path: Path) -> OpResult[tuple[Path, Path]]:
    """返回 3.11 wheel 文件和待部署的整个版本目录（含 lib 子目录）。"""
    # ZIP 内路径使用正斜杠，磁盘上的文件交给 Windows Path 处理。
    archive_root = PurePosixPath(f"TensorRT-{ARCHIVE}")
    archive_lib = archive_root / "lib"
    wheel_member = archive_root / "python" / WHEEL

    wheel_path = path.parent / WHEEL
    staged_runtime = path.parent / ARCHIVE
    staged_lib = staged_runtime / "lib"
    try:
        with zipfile.ZipFile(path) as archive:
            # 先确认核心 DLL 存在，再提取匹配的 wheel 和 lib 下的 DLL。
            archive.getinfo(str(archive_lib / "nvinfer.dll"))
            staged_lib.mkdir(parents=True)
            with archive.open(str(wheel_member)) as src, wheel_path.open("wb") as out:
                shutil.copyfileobj(src, out)

            for member in archive.infolist():
                member_path = PurePosixPath(member.filename)
                if (
                    member_path.parent != archive_lib
                    or member_path.suffix.lower() != ".dll"
                ):
                    continue

                # Windows 还会识别反斜杠和盘符。只接受不带路径的文件名。
                filename = member_path.name
                if Path(filename).name != filename or ":" in filename:
                    return err(
                        "Invalid DLL path",
                        code="legacy_trt.archive.extract_failed",
                        error_raw=member.filename,
                    )
                dll_path = staged_lib / filename
                with archive.open(member) as src, dll_path.open("wb") as out:
                    shutil.copyfileobj(src, out)
        return ok((wheel_path, staged_runtime))
    except (KeyError, OSError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
        return err(
            "Cannot extract TensorRT",
            code="legacy_trt.archive.extract_failed",
            error_raw=(path, exc),
        )
