import tempfile
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner
from . import runtime
from .archive import extract
from .download import download


def _cleanup_failed_install(
    runner: Runner, *, wheel_started: bool, runtime_started: bool
) -> None:
    """只清理本次已开始部署的组件，清理失败另行报告，保留安装失败的原始原因。"""
    if wheel_started:
        runner.notify("legacy_trt.cleanup.start")
    # 按部署的相反顺序清理。即使 DLL 被占用，也要继续尝试卸载 wheel。
    if runtime_started:
        remove_result = runtime.remove(runner)
        if not remove_result.is_ok:
            runner.notify("legacy_trt.cleanup.runtime_warning", failure=remove_result)

    if wheel_started:
        uninstall_result = runner.uninstall(
            runner.layout.inference_python_exe, ("tensorrt",)
        )
        if not uninstall_result.is_ok:
            runner.notify(
                "legacy_trt.cleanup.wheel_uninstall_warning", failure=uninstall_result
            )


def install(runner: Runner) -> OpResult[None]:
    """下载并部署旧版 TensorRT。即使用户中断，也要清除临时文件。"""
    try:
        temp_dir = Path(tempfile.mkdtemp(dir=runner.layout.temp, prefix="trt-"))
    except OSError as exc:
        return err(
            "Cannot prepare TensorRT directory",
            code="legacy_trt.install.create_temp_directory_failed",
            path=exc.filename or runner.layout.temp,
            error_raw=exc,
        )

    # pip 和 DLL 部署都可能只完成一部分，因此调用前就标记该步骤已开始。
    wheel_started = False
    runtime_started = False
    install_complete = False
    try:
        # 先在临时目录准备 wheel 和 DLL，提取失败时无需卸载已有组件。
        archive_path = temp_dir / "trt.zip"
        download_result = download(archive_path, runner.notify)
        if not download_result.is_ok:
            return download_result

        runner.notify("legacy_trt.archive.extract_start")
        extract_result = extract(archive_path)
        if not extract_result.is_ok:
            return extract_result
        wheel_path, staged_runtime = extract_result.value

        # 先安装 Python 包，随后将 DLL 和版本标记部署到同一个 3.11 环境。
        wheel_started = True
        pip_result = runner.run_pip(
            runner.layout.inference_python_exe,
            "install",
            str(wheel_path),
            "--no-deps",
            "--force-reinstall",
            failure_code="legacy_trt.wheel.install_failed",
        )
        if not pip_result.is_ok:
            return pip_result

        runner.notify("packages.tensorrt.install_success")
        runner.notify("legacy_trt.runtime.deploy_start")
        runtime_started = True
        deploy_result = runtime.deploy(runner, staged_runtime)
        if not deploy_result.is_ok:
            return deploy_result

        # 正常启动解释器并成功创建 Builder，才算部署完成。
        runner.notify("legacy_trt.verify.start")
        verify_result = runtime.verify(runner)
        if not verify_result.is_ok:
            return verify_result
        install_complete = True
        runner.notify("legacy_trt.install.success")
        return ok()
    finally:
        try:
            if not install_complete:
                _cleanup_failed_install(
                    runner,
                    wheel_started=wheel_started,
                    runtime_started=runtime_started,
                )
        finally:
            # 即使清理已装组件时再次发生异常，也要尝试删除下载目录。
            cleanup_result = runtime.remove_tree(
                temp_dir, failure_code="legacy_trt.cleanup.temp_directory_failed"
            )
            if not cleanup_result.is_ok:
                runner.notify(
                    "legacy_trt.cleanup.temp_directory_warning", failure=cleanup_result
                )
