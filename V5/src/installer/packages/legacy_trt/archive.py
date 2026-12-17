import shutil
import zipfile
from pathlib import Path, PurePosixPath

from shared.op_result import OpResult, err, ok

VERSION = "8.6.1"
ARCHIVE = "8.6.1.6"
WHEEL = f"tensorrt-{VERSION}-cp311-none-win_amd64.whl"
URL = (
    "https://developer.nvidia.com/downloads/compute/machine-learning/"
    f"tensorrt/secure/{VERSION}/zip/TensorRT-{ARCHIVE}.Windows10.x86_64.cuda-11.8.zip"
)


def extract(path: Path) -> OpResult:
    root = f"TensorRT-{ARCHIVE}"
    lib = path.parent / ARCHIVE / "lib"
    wheel = path.parent / WHEEL
    try:
        with zipfile.ZipFile(path) as archive:
            archive.getinfo(f"{root}/lib/nvinfer.dll")
            lib.mkdir(parents=True)
            with archive.open(f"{root}/python/{WHEEL}") as src, wheel.open("wb") as out:
                shutil.copyfileobj(src, out)
            for member in archive.infolist():
                file = PurePosixPath(member.filename)
                if (
                    file.parent != PurePosixPath(root, "lib")
                    or file.suffix.lower() != ".dll"
                ):
                    continue
                if Path(file.name).name != file.name or ":" in file.name:
                    return err(
                        "Invalid DLL path", code="archive", error_raw=member.filename
                    )
                with archive.open(member) as src, (lib / file.name).open("wb") as out:
                    shutil.copyfileobj(src, out)
        return ok((wheel, lib.parent))
    except (KeyError, OSError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
        return err("Cannot extract TensorRT", code="archive", error_raw=(path, exc))
