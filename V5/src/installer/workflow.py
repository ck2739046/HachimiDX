from datetime import datetime

from shared.encoder import detect_encoder
from shared.layout import Layout
from shared.op_result import OpResult, err, ok
from shared.receipt import InstallReceipt, write_receipt
from shared.version import read_version

from .backends.recommend import recommend
from .hardware.probe import probe
from .packages import legacy_trt
from .packages.dml import patch as dml
from .packages.legacy_trt import runtime
from .packages.pip_runner import Runner
from .packages.requirements import ELA, Install
from .plan import Plan, make_plan


def preflight(plan: Plan, runner: Runner) -> OpResult:
    layout = runner.layout
    required = [layout.main]
    if plan.main:
        required.append(layout.assets / ELA)
    if plan.inference:
        required.append(layout.inference)
    if plan.dml:
        required.extend(dml.sources())
        required.extend(dml.sources(restore=True))
    for path in required:
        if not path.is_file():
            return err(
                f"Missing file {path}", code="missing", path=path, error_raw=path
            )
    for exe, minor in environments(layout, not plan.inference):
        result = runner.check_python(exe, minor)
        if not result.is_ok:
            return result
    return ok()


def execute(plan: Plan, runner: Runner) -> OpResult:
    result = preflight(plan, runner)
    if not result.is_ok:
        return result
    if plan.uninstall:
        runner.notify("removing")
        result = dml.patch(runner, restore=True)
        if not result.is_ok:
            runner.notify("restore_warning", failure=result)
        result = runner.uninstall(plan.uninstall)
        if not result.is_ok:
            return result
        result = runtime.remove(runner)
        if not result.is_ok:
            return result
    runner.notify("installing")
    for step in plan.main:
        result = runner.install(runner.layout.main, step)
        if not result.is_ok:
            return result
    for step in plan.inference:
        if step.conflicts:
            result = runner.install_with_conflicts(step)
        else:
            result = runner.install(runner.layout.inference, step)
        if not result.is_ok:
            return result
    if plan.legacy:
        return legacy_trt.install(runner)
    if plan.dml:
        runner.notify("applying")
        return dml.patch(runner)
    return ok()


def handoff(plan: Plan, language, runner: Runner):
    encoder = None
    if plan.include_preferences:
        runner.notify("encoding")
        assets = runner.layout.assets
        result = detect_encoder(
            assets / "ffmpeg/bin/ffmpeg.exe", assets / "test_h264.mp4"
        )
        if result.is_ok:
            encoder = result.value
            runner.notify("encoder", encoder=encoder)
        else:
            runner.notify("encoder_warning", failure=result)
    receipt = InstallReceipt(
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        language=language if plan.include_preferences else None,
        model_backend=plan.choice.backend if plan.choice else None,
        ffmpeg_hw_encoder=encoder,
    )
    result = write_receipt(runner.layout.receipt, receipt)
    if not result.is_ok:
        runner.notify("receipt_warning", failure=result)


def environments(layout, lite):
    yield layout.main, 15
    if not lite:
        yield layout.inference, 11


def run(layout: Layout, action: str | None, ui) -> OpResult[bool]:
    """Return True only when the user wants to launch after a successful install."""

    # 打印 banner
    ui.banner(layout.assets / "HachimiDX_Banner.txt")
    # 询问语言
    language = ui.ask_language()
    if language is None:  # 用户选择了 exit
        return ok(False)
    # 读取软件版本信息
    # lite/full 的安装流程不一样
    result: OpResult = read_version(layout.version)
    if not result.is_ok:
        return result
    app_info = result.value
    ui.notify("edition", version=app_info.version, edition=app_info.edition)
    # 询问是否启用下载镜像源
    enable_mirrors = ui.ask_enable_mirrors()
    if enable_mirrors is None:  # 用户选择了 exit
        return ok(False)
    # 创建临时目录
    try:
        layout.temp.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return err("Cannot create temp directory", code="temp", error_raw=exc)

    runner = Runner(layout, enable_mirrors, ui.notify)
    for exe, minor in environments(layout, app_info.is_lite):
        ui.notify("upgrade", path=exe)
        result = runner.check_python(exe, minor)
        if result.is_ok:
            result = runner.install(exe, Install(("pip", "wheel")), "--upgrade")
        if not result.is_ok:
            ui.notify("upgrade_warning", failure=result)

    choice = None
    if not app_info.is_lite:
        if action not in ("install", "reinstall"):
            action = ui.ask_action()
            if action is None:
                return ok(False)
        if action == "reinstall" and not ui.ask_confirm():
            return ok(False)
        ui.notify("detecting")
        hardware = probe(layout)
        if not hardware.cpu.is_ok:
            ui.notify("cpu_unknown", failure=hardware.cpu)
        choice = ui.ask_backend(recommend(hardware))
        if choice is None:
            return ok(False)

    plan = make_plan(app_info.edition, action, enable_mirrors, choice)
    if not plan.is_ok:
        return plan
    result = execute(plan.value, runner)
    if not result.is_ok:
        return err("Installation failed", code="failed", inner=result)
    handoff(plan.value, language, runner)
    ui.notify("done")
    return ok(ui.ask_open_app())
