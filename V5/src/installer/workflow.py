from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from shared.encoder import detect_encoder
from shared.layout import Layout
from shared.op_result import OpResult, err, ok
from shared.receipt import Backend, InstallReceipt, Language, write_receipt
from shared.version import AppInfo, read_version

from .backends.models import Choice
from .backends.recommend import recommend
from .hardware.probe import probe
from .packages import legacy_trt
from .packages.dml import patch as dml
from .packages.legacy_trt import runtime
from .packages.pip_runner import Runner
from .packages.requirements import REMOVE, Install, inference_packages, main_packages

if TYPE_CHECKING:
    from .cli.menu import Console


Mode = Literal["install_lite", "install_full", "reinstall_full"]


def _check_required_files(paths: Iterable[Path]) -> OpResult[None]:
    for path in paths:
        if not path.is_file():
            return err(
                f"Missing file {path}",
                code="shared.file.not_found",
                path=path,
                error_raw=path,
            )
    return ok()


def preflight(runner: Runner, mode: Mode, choice: Choice | None) -> OpResult[None]:
    """在卸载或覆盖任何文件前，检查依赖组合、解释器和本地资源。"""
    is_lite = mode == "install_lite"
    if is_lite:
        valid = choice is None
    else:
        valid = (
            mode in ("install_full", "reinstall_full")
            and choice is not None
            and choice.is_compatible
        )
    if not valid:
        return err(
            "Invalid installation selection",
            code="installer.preflight.invalid_backend_plan",
            error_raw=(mode, choice),
        )

    envs = tuple(environments(runner.layout, lite=is_lite))
    required_files = [exe for exe, _ in envs]
    if choice is not None and choice.backend == Backend.DML:
        required_files.extend(dml.sources())
        required_files.extend(dml.sources(restore=True))

    files_result = _check_required_files(required_files)
    if not files_result.is_ok:
        return files_result

    for exe, minor in envs:
        result = runner.check_python(exe, minor)
        if not result.is_ok:
            return result
    return ok()


def _restore_dml_originals(runner: Runner) -> None:
    # 尚未安装 Ultralytics 时也可能进入重装流程。恢复原件失败只警告。
    runner.notify("dml.restore.start")
    restore_result = dml.patch(runner, restore=True)
    if restore_result.is_ok:
        runner.notify("dml.restore.success")
    else:
        runner.notify("dml.restore.continue_warning", failure=restore_result)


def _remove_old_backend(runner: Runner) -> OpResult[None]:
    # 后续卸载 pip 包或删除旧 TensorRT 运行库任一步失败，都停止安装。
    runner.notify("installer.dependencies.remove_old_backends")
    uninstall_result = runner.uninstall(runner.layout.inference_python_exe, REMOVE)
    if not uninstall_result.is_ok:
        return uninstall_result
    runner.notify("pip.uninstall.success")

    remove_result = runtime.remove(runner)
    if not remove_result.is_ok:
        return err(
            "Cannot remove TensorRT runtime",
            code="legacy_trt.runtime.remove_previous_failed",
            inner=remove_result,
        )
    return ok()


def execute(
    runner: Runner, mode: Mode, choice: Choice | None, *, mirrors: bool
) -> OpResult[None]:
    preflight_result = preflight(runner, mode, choice)
    if not preflight_result.is_ok:
        return preflight_result

    if mode == "reinstall_full":
        _restore_dml_originals(runner)
        cleanup_result = _remove_old_backend(runner)
        if not cleanup_result.is_ok:
            return cleanup_result

    runner.notify("installer.dependencies.install_start")
    if mode != "reinstall_full":
        step = main_packages(is_lite=mode == "install_lite")
        result = runner.install(runner.layout.main_python_exe, step, mirrors=mirrors)
        if not result.is_ok:
            return result

    if choice is None:
        return ok()

    for step in inference_packages(choice):
        result = runner.install(
            runner.layout.inference_python_exe, step, mirrors=mirrors
        )
        if not result.is_ok:
            return result

    # 这两个后端在 pip 安装完成后还需要部署额外的文件。
    if choice.is_legacy_trt:
        return legacy_trt.install(runner)
    if choice.backend == Backend.DML:
        runner.notify("dml.patch.apply_start")
        patch_result = dml.patch(runner)
        if not patch_result.is_ok:
            return err(
                "DirectML patch failed",
                code="dml.patch.apply_failed",
                inner=patch_result,
            )
        runner.notify("dml.patch.apply_success")
    return ok()


def handoff(runner: Runner, backend: Backend | None, language: Language | None) -> None:
    """重装时不传语言，保留主程序原有的语言和编码器设置。"""
    encoder = None
    if language is not None:
        runner.notify("installer.encoder.detect_start")
        assets = runner.layout.assets
        ffmpeg = assets / "ffmpeg/bin/ffmpeg.exe"
        sample = assets / "test_h264.mp4"
        encoder_result = detect_encoder(ffmpeg, sample)
        if encoder_result.is_ok:
            encoder = encoder_result.value
            runner.notify("installer.encoder.recommended", encoder=encoder)
        else:
            runner.notify(
                "installer.encoder.keep_settings_warning", failure=encoder_result
            )

    receipt = InstallReceipt(
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        language=language,
        model_backend=backend,
        ffmpeg_hw_encoder=encoder,
    )
    write_result = write_receipt(runner.layout.receipt, receipt)
    if not write_result.is_ok:
        runner.notify("installer.receipt.handoff_warning", failure=write_result)


def environments(layout: Layout, lite: bool) -> Iterator[tuple[Path, int]]:
    """依次给出解释器路径和要求的 Python 3 次版本号。"""
    yield layout.main_python_exe, 15
    if not lite:
        yield layout.inference_python_exe, 11


def _upgrade_tools(runner: Runner, *, is_lite: bool, mirrors: bool) -> None:
    """每个环境单独尝试升级。某个环境升级失败时仍继续后面的流程。"""
    tools = Install(packages=("pip", "wheel"))
    for exe, minor in environments(runner.layout, lite=is_lite):
        runner.notify("pip.upgrade.start", path=exe)
        result = runner.check_python(exe, minor)
        if result.is_ok:
            result = runner.install(exe, tools, mirrors=mirrors, upgrade=True)
        if not result.is_ok:
            runner.notify("pip.upgrade.skip_warning", failure=result)


def run(layout: Layout, action: str | None, ui: "Console") -> OpResult[bool | None]:
    """
    执行安装流程
    ok(True):  安装成功，启动 HachimiDX
    ok(False): 安装成功，不启动 HachimiDX
    ok(None):  安装中断，用户在菜单选择退出，或重装二次确认时选取消
    err():     安装失败
    """

    # 打印 banner
    ui.banner(layout.assets / "HachimiDX_Banner.txt")

    # 询问语言
    language = ui.ask_language()
    if language is None:  # 用户选择了 exit
        return ok()

    # 读取软件版本信息
    # lite/full 的安装流程不一样
    version_result: OpResult[AppInfo] = read_version(layout.version)
    if not version_result.is_ok:
        return version_result
    app_info = version_result.value
    ui.notify(
        "installer.version.banner", version=app_info.version, edition=app_info.edition
    )

    # 询问是否启用下载镜像源
    enable_mirrors = ui.ask_enable_mirrors()
    if enable_mirrors is None:  # 用户选择了 exit
        return ok()

    # 先确认所需解释器都存在，避免升级主环境后才发现推理环境缺失。
    envs = environments(layout, lite=app_info.is_lite)
    files_result = _check_required_files(exe for exe, _ in envs)
    if not files_result.is_ok:
        return files_result

    # 创建临时目录
    try:
        layout.temp.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return err(
            "Cannot create temp directory",
            code="installer.preflight.create_temp_directory_failed",
            path=layout.temp,
            error_raw=exc,
        )

    # 选择操作前只升级工具。此时退出菜单不会卸载旧后端。
    runner = Runner(layout, ui.notify)
    _upgrade_tools(runner, is_lite=app_info.is_lite, mirrors=enable_mirrors)

    # 只有 Full 需要选择操作和推理后端
    choice = None
    mode: Mode
    if app_info.is_lite:
        # Lite 即使收到 reinstall 参数，也只安装主环境。
        mode = "install_lite"
    else:
        if action not in ("install", "reinstall"):
            action = ui.ask_action()
            if action is None:  # 用户选择了 exit
                return ok()

        mode = "install_full" if action == "install" else "reinstall_full"
        if mode == "reinstall_full" and not ui.ask_confirm():
            return ok()

        # 提前探测各推理后端的硬件可用性
        ui.notify("backend.probe.start")
        hardware = probe(layout)
        if not hardware.cpu.is_ok:
            ui.notify("hardware.cpu.detect_failed", failure=hardware.cpu)
        reports = recommend(hardware)
        # 选择推理后端
        choice = ui.ask_backend(reports)
        if choice is None:  # 用户选择了 exit
            return ok()

    install_result = execute(runner, mode, choice, mirrors=enable_mirrors)
    if not install_result.is_ok:
        return err(
            "Installation failed",
            code="installer.workflow.failed",
            inner=install_result,
        )

    backend = choice.backend if choice is not None else None
    handoff(runner, backend, language=None if mode == "reinstall_full" else language)
    ui.notify("installer.workflow.completed")
    launch_requested = ui.ask_open_app()
    return ok(launch_requested)
