from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from shared.encoder import detect_encoder
from shared.layout import Layout
from shared.op_result import OpResult, err, ok
from shared.receipt import InstallReceipt, Language, write_receipt
from shared.version import AppInfo, read_version

from .backends.recommend import recommend
from .hardware.probe import probe
from .packages import legacy_trt
from .packages.dml import patch as dml
from .packages.legacy_trt import runtime
from .packages.pip_runner import Runner
from .packages.requirements import ELA, Install
from .plan import Plan, make_plan

if TYPE_CHECKING:
    from .cli.menu import Console


def preflight(plan: Plan, runner: Runner) -> OpResult[None]:
    """在卸载或覆盖任何文件前，确认本次要用的解释器和本地资源都可用。"""
    layout = runner.layout
    required_files = [layout.main_python_exe]
    if not plan.is_reinstall:
        required_files.append(layout.assets / ELA)
    if not plan.is_lite:
        required_files.append(layout.inference_python_exe)
    if plan.dml:
        required_files.extend(dml.sources())
        required_files.extend(dml.sources(restore=True))

    for path in required_files:
        if not path.is_file():
            return err(
                f"Missing file {path}", code="missing", path=path, error_raw=path
            )

    for exe, minor in environments(layout, lite=plan.is_lite):
        result = runner.check_python(exe, minor)
        if not result.is_ok:
            return result
    return ok()


def _remove_old_backend(plan: Plan, runner: Runner) -> OpResult[None]:
    runner.notify("removing")

    # 尚未安装 Ultralytics 时也可能进入重装流程。恢复原件失败只警告。
    restore_result = dml.patch(runner, restore=True)
    if not restore_result.is_ok:
        runner.notify("restore_warning", failure=restore_result)

    # 后续卸载 pip 包或删除旧 TensorRT 运行库任一步失败，都停止安装。
    uninstall_result = runner.uninstall(plan.uninstall)
    if not uninstall_result.is_ok:
        return uninstall_result
    runner.notify("uninstall_success")

    remove_result = runtime.remove(runner)
    if not remove_result.is_ok:
        return err(
            "Cannot remove TensorRT runtime", code="runtime_remove", inner=remove_result
        )
    return ok()


def execute(plan: Plan, runner: Runner) -> OpResult[None]:
    preflight_result = preflight(plan, runner)
    if not preflight_result.is_ok:
        return preflight_result

    if plan.is_reinstall:
        cleanup_result = _remove_old_backend(plan, runner)
        if not cleanup_result.is_ok:
            return cleanup_result

    # 先装主程序，再装推理环境。计划中没有安排的步骤自然跳过。
    runner.notify("installing")
    for step in plan.main:
        result = runner.install(
            runner.layout.main_python_exe, step, mirrors=plan.mirrors
        )
        if not result.is_ok:
            return result

    for step in plan.inference:
        if step.conflicts:
            result = runner.install_with_conflicts(step, mirrors=plan.mirrors)
        else:
            result = runner.install(
                runner.layout.inference_python_exe, step, mirrors=plan.mirrors
            )
        if not result.is_ok:
            return result

    # 这两个后端在 pip 安装完成后还需要部署额外的文件。
    if plan.legacy:
        return legacy_trt.install(runner)
    if plan.dml:
        runner.notify("applying")
        patch_result = dml.patch(runner)
        if not patch_result.is_ok:
            return err("DirectML patch failed", code="dml_failed", inner=patch_result)
        runner.notify("dml_success")
    return ok()


def handoff(plan: Plan, language: Language, runner: Runner) -> None:
    """只交接这次安装确定的设置。探测或写入失败时保留已装好的依赖。"""
    selected_backend = None
    if plan.choice is not None:
        selected_backend = plan.choice.backend

    # 用户可能临时用英文重装后端。此时主程序的语言和编码器都要保持原值。
    app_language = None
    encoder = None
    if not plan.is_reinstall:
        app_language = language
        runner.notify("encoding")
        assets = runner.layout.assets
        ffmpeg = assets / "ffmpeg/bin/ffmpeg.exe"
        sample = assets / "test_h264.mp4"
        encoder_result = detect_encoder(ffmpeg, sample)
        if encoder_result.is_ok:
            encoder = encoder_result.value
            runner.notify("encoder", encoder=encoder)
        else:
            runner.notify("encoder_warning", failure=encoder_result)

    receipt = InstallReceipt(
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        language=app_language,
        model_backend=selected_backend,
        ffmpeg_hw_encoder=encoder,
    )
    write_result = write_receipt(runner.layout.receipt, receipt)
    if not write_result.is_ok:
        runner.notify("receipt_warning", failure=write_result)


def environments(layout: Layout, lite: bool) -> Iterator[tuple[Path, int]]:
    """依次给出解释器路径和要求的 Python 3 次版本号。"""
    yield layout.main_python_exe, 15
    if not lite:
        yield layout.inference_python_exe, 11


def _upgrade_tools(runner: Runner, *, is_lite: bool, mirrors: bool) -> None:
    """每个环境单独尝试升级。某个环境升级失败时仍继续后面的流程。"""
    tools = Install(packages=("pip", "wheel"))
    for exe, minor in environments(runner.layout, lite=is_lite):
        runner.notify("upgrade", path=exe)
        result = runner.check_python(exe, minor)
        if result.is_ok:
            result = runner.install(exe, tools, mirrors=mirrors, upgrade=True)
        if not result.is_ok:
            runner.notify("upgrade_warning", failure=result)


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
    ui.notify("edition", version=app_info.version, edition=app_info.edition)

    # 询问是否启用下载镜像源
    enable_mirrors = ui.ask_enable_mirrors()
    if enable_mirrors is None:  # 用户选择了 exit
        return ok()

    # 创建临时目录
    try:
        layout.temp.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return err("Cannot create temp directory", code="temp", error_raw=exc)

    # 选择操作前只升级工具。此时退出菜单不会卸载旧后端。
    runner = Runner(layout, ui.notify)
    _upgrade_tools(runner, is_lite=app_info.is_lite, mirrors=enable_mirrors)

    # 只有 Full 需要选择操作和推理后端
    choice = None
    if not app_info.is_lite:
        # ask action
        if action not in ("install", "reinstall"):
            action = ui.ask_action()
            if action is None:  # 用户选择了 exit
                return ok()

        # reinstall 操作需要额外确认
        if action == "reinstall":  # noqa: SIM102
            if not ui.ask_confirm():  # 用户选择了 exit
                return ok()

        # 提前探测各推理后端的硬件可用性
        ui.notify("detecting")
        hardware = probe(layout)
        if not hardware.cpu.is_ok:
            ui.notify("cpu_unknown", failure=hardware.cpu)
        reports = recommend(hardware)
        # 选择推理后端
        choice = ui.ask_backend(reports)
        if choice is None:  # 用户选择了 exit
            return ok()

    # 所有选择都已确定，生成安装计划
    plan_result = make_plan(app_info.edition, action, enable_mirrors, choice)
    if not plan_result.is_ok:
        return plan_result
    plan = plan_result.value

    # 执行安装计划
    install_result = execute(plan, runner)
    if not install_result.is_ok:
        return err("Installation failed", code="failed", inner=install_result)

    # 安装完成后，发布交接文件
    handoff(plan, language, runner)
    ui.notify("done")
    launch_requested = ui.ask_open_app()
    return ok(launch_requested)
