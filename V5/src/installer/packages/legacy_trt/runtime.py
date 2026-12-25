import shutil
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner
from .archive import ARCHIVE, VERSION


def remove_tree(path: Path, *, failure_code: str) -> OpResult[None]:
    # 目录原本不存在时可以继续。实际删除时的权限或占用错误必须保留。
    try:
        path.lstat()
    except FileNotFoundError:
        return ok()
    except OSError as exc:
        return err("Cannot access directory", code=failure_code, error_raw=(path, exc))
    try:
        shutil.rmtree(path)
        return ok()
    except OSError as exc:
        return err("Cannot delete directory", code=failure_code, error_raw=(path, exc))


def _runtime_root(runner: Runner) -> Path:
    return runner.layout.inference_python_exe.parent / "tensorrt_runtime"


def remove(runner: Runner) -> OpResult[None]:
    return remove_tree(
        _runtime_root(runner), failure_code="legacy_trt.runtime.remove_failed"
    )


def deploy(runner: Runner, stage: Path) -> OpResult[None]:
    remove_result = remove(runner)
    if not remove_result.is_ok:
        return err(
            "Cannot deploy TensorRT",
            code="legacy_trt.runtime.deploy_failed",
            inner=remove_result,
        )

    # DLL 就位后再写 current.txt。sitecustomize.py 通过它找到对应版本的 lib。
    root = _runtime_root(runner)
    version_dir = root / ARCHIVE
    marker = root / "current.txt"
    try:
        root.mkdir()
        stage.rename(version_dir)
        marker.write_text(ARCHIVE, encoding="utf-8")
        return ok()
    except OSError as exc:
        return err(
            "Cannot deploy TensorRT",
            code="legacy_trt.runtime.deploy_failed",
            error_raw=(root, exc),
        )


def verify(runner: Runner) -> OpResult[None]:
    # 由 3.11 自带的 sitecustomize.py 加载 DLL。额外指定搜索路径会掩盖部署错误。
    script = f"""
import json
import sys
import tensorrt as trt

actual = str(trt.__version__)
expected = {VERSION!r}
if actual != expected and not actual.startswith(expected + '.'):
    sys.exit(f'Unexpected TensorRT version {{actual}}')

logger = trt.Logger(trt.Logger.ERROR)
builder = trt.Builder(logger)
print(json.dumps(builder is not None))
"""
    # 只有子进程正常退出且输出 JSON true 才算成功。
    result = runner.query(runner.layout.inference_python_exe, script, timeout=90)
    if not result.is_ok:
        return err(
            "TensorRT Builder failed",
            code="legacy_trt.verify.builder_failed",
            inner=result,
        )
    if result.value is not True:
        return err(
            "TensorRT Builder failed",
            code="legacy_trt.verify.builder_failed",
            error_raw=result.value,
        )
    return ok()
