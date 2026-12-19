import tempfile
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner
from . import runtime
from .archive import extract
from .download import download


def install(runner: Runner) -> OpResult:
    try:
        temp = Path(tempfile.mkdtemp(dir=runner.layout.temp, prefix="trt-"))
    except OSError as exc:
        return err("Cannot prepare TensorRT directory", code="temp", error_raw=exc)
    wheel_started = runtime_started = success = False
    try:
        path = temp / "trt.zip"
        result = download(path, runner.notify)
        if not result.is_ok:
            return result
        result = extract(path)
        if not result.is_ok:
            return result
        wheel, stage = result.value
        wheel_started = True
        result = runner.run_pip(
            runner.layout.inference,
            "install",
            str(wheel),
            "--no-deps",
            "--force-reinstall",
        )
        if not result.is_ok:
            return result
        runtime_started = True
        result = runtime.deploy(runner, stage)
        if not result.is_ok:
            return result
        result = runtime.verify(runner)
        if not result.is_ok:
            return result
        success = True
        return ok()
    finally:
        # Keep the original exception/result, including KeyboardInterrupt.
        try:
            if not success and runtime_started:
                cleanup = runtime.remove(runner)
                if not cleanup.is_ok:
                    runner.notify("cleanup", failure=cleanup)
            if not success and wheel_started:
                cleanup = runner.uninstall(("tensorrt",))
                if not cleanup.is_ok:
                    runner.notify("cleanup", failure=cleanup)
        finally:
            cleanup = runtime.remove_tree(temp)
            if not cleanup.is_ok:
                runner.notify("cleanup", failure=cleanup)
