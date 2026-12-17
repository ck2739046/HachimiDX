import shutil
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner

TARGETS = ("nn/backends/onnx.py", "engine/exporter.py")
LOCATE = """
import importlib.metadata as md, json
print(json.dumps(str(md.distribution('ultralytics').locate_file('ultralytics').resolve())))
"""


def sources(restore=False) -> tuple[Path, ...]:
    base = Path(__file__).parent / ("original" if restore else "modified")
    return tuple(base / Path(file).name for file in TARGETS)


def patch(runner: Runner, *, restore=False) -> OpResult:
    exe = runner.layout.inference
    result = runner.query(exe, LOCATE)
    if not result.is_ok:
        return result
    if not isinstance(result.value, str) or not Path(result.value).is_relative_to(
        exe.parent
    ):
        return err(
            "Unexpected Ultralytics directory", code="metadata", error_raw=result.value
        )
    copies = [
        (src, Path(result.value) / target)
        for src, target in zip(sources(restore), TARGETS)
    ]
    for src, dst in copies:
        for path in (src, dst):
            if not path.is_file():
                return err(f"Missing {path}", code="missing", path=path, error_raw=path)
    for src, dst in copies:
        try:
            shutil.copyfile(src, dst)
        except OSError as exc:
            return err(
                "DML copy failed", code="patch", path=dst, error_raw=(src, dst, exc)
            )
    return ok()
