import shutil
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner
from .archive import ARCHIVE, VERSION


def remove_tree(path: Path) -> OpResult:
    try:
        path.lstat()
    except FileNotFoundError:
        return ok()
    except OSError as exc:
        return err(
            "Cannot access runtime directory", code="cleanup", error_raw=(path, exc)
        )
    try:
        shutil.rmtree(path)
        return ok()
    except OSError as exc:
        return err(
            "Cannot delete runtime directory", code="cleanup", error_raw=(path, exc)
        )


def remove(runner: Runner):
    return remove_tree(runner.layout.inference.parent / "tensorrt_runtime")


def deploy(runner: Runner, stage: Path) -> OpResult:
    result = remove(runner)
    if not result.is_ok:
        return result
    root = runner.layout.inference.parent / "tensorrt_runtime"
    try:
        root.mkdir()
        stage.rename(root / ARCHIVE)
        (root / "current.txt").write_text(ARCHIVE, encoding="utf-8")
        return ok()
    except OSError as exc:
        return err("Cannot deploy TensorRT", code="deploy", error_raw=(root, exc))


def verify(runner: Runner) -> OpResult:
    # Normal sitecustomize startup must supply all runtime and Torch DLLs.
    script = f"""
import json, sys, tensorrt as trt
actual = str(trt.__version__)
expected = {VERSION!r}
if actual != expected and not actual.startswith(expected + '.'):
    sys.exit(f'Unexpected TensorRT version {{actual}}')
logger = trt.Logger(trt.Logger.ERROR)
builder = trt.Builder(logger)
print(json.dumps(builder is not None))
"""
    result = runner.query(runner.layout.inference, script, timeout=90)
    if not result.is_ok or result.value is not True:
        return err(
            "TensorRT Builder failed",
            code="builder",
            inner=result,
            error_raw=result.value,
        )
    return ok()
