from collections.abc import Iterable, Iterator
from datetime import datetime
from enum import Enum, auto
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


class Outcome(Enum):
    """安装流程的三种正常结果。失败原因由 OpResult 携带。"""

    CANCELLED = auto()
    INSTALLED = auto()
    LAUNCH = auto()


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

    # 先检查所有文件是否齐全，再逐个运行解释器。两次遍历共用同一份清单。
    environments = tuple(get_environments(runner.layout, lite=is_lite))
    required_files = [python_exe for python_exe, _ in environments]
    if choice is not None and choice.backend == Backend.DML:
        # 同时检查补丁和原件，避免卸载旧后端后才发现无法应用或恢复补丁。
        required_files.extend(dml.sources())
        required_files.extend(dml.sources(restore=True))

    files_result = _check_required_files(required_files)
    if not files_result.is_ok:
        return files_result

    for python_exe, minor_version in environments:
        check_result = runner.check_python(python_exe, minor_version)
        if not check_result.is_ok:
            return check_result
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


def execute(runner: Runner, mode: Mode, choice: Choice | None) -> OpResult[None]:
    """按安装模式准备环境，再按所选后端的依赖顺序逐组安装。"""
    # 工具升级失败可以继续。真正卸载或安装依赖前，必须重新确认环境可用。
    preflight_result = preflight(runner, mode, choice)
    if not preflight_result.is_ok:
        return preflight_result

    if mode == "reinstall_full":
        # 重装仅修改推理环境。先恢复共享文件，再卸载旧后端。
        _restore_dml_originals(runner)
        cleanup_result = _remove_old_backend(runner)
        if not cleanup_result.is_ok:
            return cleanup_result

    runner.notify("installer.dependencies.install_start")
    if mode != "reinstall_full":
        main_step = main_packages(is_lite=mode == "install_lite")
        main_result = runner.install(runner.layout.main_python_exe, main_step)
        if not main_result.is_ok:
            return main_result

    # 通过预检后，只有 Lite 没有推理后端。
    if choice is None:
        return ok()

    for step in inference_packages(choice):
        step_result = runner.install(runner.layout.inference_python_exe, step)
        if not step_result.is_ok:
            return step_result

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

    # 编码器检测失败时省略该字段，其余选择仍然可以交给主程序。
    receipt = InstallReceipt(
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        language=language,
        model_backend=backend,
        ffmpeg_hw_encoder=encoder,
    )
    write_result = write_receipt(runner.layout.receipt, receipt)
    if not write_result.is_ok:
        # 依赖已经装好，交接文件写入失败只需警告。
        runner.notify("installer.receipt.handoff_warning", failure=write_result)


def get_environments(layout: Layout, lite: bool) -> Iterator[tuple[Path, int]]:
    """依次给出解释器路径和 Python 3 次版本号。Lite 只使用 3.15 主环境。"""
    yield layout.main_python_exe, 15
    if not lite:
        yield layout.inference_python_exe, 11


def _upgrade_tools(runner: Runner, *, is_lite: bool) -> None:
    """每个环境单独尝试升级。某个环境升级失败时仍继续后面的流程。"""
    tools = Install(packages=("pip", "wheel"), success_code="pip.upgrade.success")
    for python_exe, minor_version in get_environments(runner.layout, lite=is_lite):
        runner.notify("pip.upgrade.start", path=python_exe)
        check_result = runner.check_python(python_exe, minor_version)
        if not check_result.is_ok:
            runner.notify("pip.upgrade.skip_warning", failure=check_result)
            continue

        upgrade_result = runner.install(python_exe, tools, upgrade=True)
        if not upgrade_result.is_ok:
            runner.notify("pip.upgrade.skip_warning", failure=upgrade_result)


def run(layout: Layout, action: str | None, ui: "Console") -> OpResult[Outcome]:
    """运行安装流程。主动退出、完成安装和请求启动由入口分别收尾。"""
    # 先显示横幅和双语菜单。用户在此退出时，无需读取版本文件。
    ui.banner(layout.assets / "HachimiDX_Banner.txt")
    language = ui.ask_language()
    if language is None:
        return ok(Outcome.CANCELLED)

    # 发行类型决定需要哪些 Python 环境，以及是否显示推理后端菜单。
    version_result: OpResult[AppInfo] = read_version(layout.version)
    if not version_result.is_ok:
        return version_result
    app_info = version_result.value
    ui.notify(
        "installer.version.banner", version=app_info.version, edition=app_info.edition
    )

    # False 表示只用官方源，None 才表示退出安装。
    enable_mirrors = ui.ask_enable_mirrors()
    if enable_mirrors is None:
        return ok(Outcome.CANCELLED)

    # 先确认所需解释器都存在，避免升级主环境后才发现推理环境缺失。
    environments = get_environments(layout, lite=app_info.is_lite)
    files_result = _check_required_files(python_exe for python_exe, _ in environments)
    if not files_result.is_ok:
        return files_result

    # 选择操作前只升级工具。此时退出菜单不会卸载旧后端。
    runner = Runner(layout, ui.notify, mirrors=enable_mirrors, journal=ui.journal)
    _upgrade_tools(runner, is_lite=app_info.is_lite)

    # 只有 Full 需要选择操作和推理后端。
    choice: Choice | None = None
    mode: Mode
    if app_info.is_lite:
        # Lite 即使收到 reinstall 参数，也只安装主环境。
        mode = "install_lite"
    else:
        # 从 BAT 指定操作时跳过操作菜单，重装仍需单独确认。
        if action is None:
            action = ui.ask_action()
            if action is None:
                return ok(Outcome.CANCELLED)

        if action == "reinstall":
            # 只有明确选择“是”才继续，“否”和“退出”都保留原有后端。
            if not ui.ask_confirm():
                return ok(Outcome.CANCELLED)
            mode = "reinstall_full"
        else:
            mode = "install_full"

        # CPU 名称只影响报告展示，读取失败时仍可选择 ONNX CPU。
        ui.notify("backend.probe.start")
        hardware = probe(layout)
        if not hardware.cpu.is_ok:
            ui.notify("hardware.cpu.detect_failed", failure=hardware.cpu)

        # 先完成后端和依赖组合的选择，中途退出不会清理旧环境。
        reports = recommend(hardware)
        choice = ui.ask_backend(reports)
        if choice is None:
            return ok(Outcome.CANCELLED)

    # 安装失败时保留原始失败链，不写入本次成功记录。
    install_result = execute(runner, mode, choice)
    if not install_result.is_ok:
        return err(
            "Installation failed",
            code="installer.workflow.failed",
            inner=install_result,
        )

    # 重装只交接后端和时间，避免本次菜单语言覆盖主程序的语言和编码器设置。
    backend = choice.backend if choice is not None else None
    receipt_language = None if mode == "reinstall_full" else language
    handoff(runner, backend, language=receipt_language)

    # 先完成交接，再询问是否启动主程序，以便它首次打开就能读取安装选择。
    ui.notify("installer.workflow.completed")
    if ui.ask_open_app():
        return ok(Outcome.LAUNCH)
    return ok(Outcome.INSTALLED)
