import ctypes
import subprocess
import sys
import traceback
from datetime import datetime
from uuid import uuid4

from shared.layout import Layout
from shared.op_result import OpResult, err, format_op_result

from .cli.color import cyan, yellow
from .cli.console_icon import set_console_icon
from .cli.menu import Console
from .cli.pause import pause
from .install_log import InstallLog, prepare_log, publish_log
from .locales import bilingual
from .workflow import run

# 主程序已启动，install.bat 将此返回码转为成功。
LAUNCHED = 273


def launch(layout: Layout, ui: Console) -> bool:
    exe = layout.root / "HachimiDX.exe"
    ui.notify("app.launch.start")
    try:
        subprocess.Popen([str(exe)], cwd=layout.root)
    except OSError as exc:
        # 依赖已安装成功，启动失败只需提示用户。
        failure = err(
            "Launch failed", code="app.launch.failed", path=exe, error_raw=exc
        )
        ui.notify("app.launch.failed", failure=failure)
        return False
    return True


def main(args: list[str]) -> int:
    layout = Layout.current()
    draft = layout.temp / f"installer-{uuid4().hex}.txt"
    try:
        layout.temp.mkdir(parents=True, exist_ok=True)
        prepared = prepare_log(draft, layout.install_log)
    except OSError as exc:
        prepared = err(
            "Cannot create installation log directory",
            code="bootstrap.log.start_failed",
            error_raw=(layout.temp, exc),
        )
    if not prepared.is_ok:
        print(yellow(format_op_result(prepared, tr=bilingual)))
        pause()
        return 1

    status = 0
    should_pause = True
    journal = InstallLog(draft)
    ui = Console(layout.install_log, journal)
    try:
        ui.line(datetime.now().strftime("%Y/%m/%d %H:%M:%S"))
        if sys.stdout.isatty():
            icon_result = set_console_icon(layout.main_icon)
            if not icon_result.is_ok:
                ui.diagnostic(icon_result)

        # 进入安装流程
        requested_action = args[0] if args else None
        result: OpResult[bool | None] = run(layout, requested_action, ui)

        # 处理安装结果
        if not result.is_ok:
            # 安装失败，打印日志路径和诊断信息
            ui.notify("event.installer.fatal", failure=result)
            status = 1
        elif result.value is True:
            # 安装成功，启动 HachimiDX
            launched = launch(layout, ui)
            status = LAUNCHED if launched else 0
            should_pause = not launched
        elif result.value is False:
            # 安装成功，不启动 HachimiDX
            should_pause = False
        else:
            # 返回 ok() 但是 value = None
            # 安装中断，一般是用户在菜单中选择了 exit 或取消重装
            should_pause = True

    except (KeyboardInterrupt, EOFError):
        ui.notify("installer.workflow.interrupted")
        ui.line(ui.tr("installer.log.path", path=ui.log), cyan)
        status = 1
    except Exception as exc:  # noqa: BLE001 — 入口统一记录意外异常和完整堆栈。
        failure = err(
            "Installer error", code="installer.workflow.unexpected_error", error_raw=exc
        )
        ui.notify(
            "event.installer.fatal", failure=failure, stack=traceback.format_exc()
        )
        status = 1

    ui.finish_progress()
    saved = journal.failure
    if saved is None:
        saved = publish_log(draft, layout.install_log)
    if not saved.is_ok:
        print(yellow(format_op_result(saved, tr=bilingual)))
        status = 1
        should_pause = True

    if should_pause:
        pause(colored=True)
    return status


if __name__ == "__main__":
    kernel = ctypes.windll.kernel32
    kernel.SetConsoleTitleW("HachimiDX Installer")
    kernel.GetStdHandle.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.GetStdHandle(-11))
    mode = ctypes.c_uint32()
    if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel.SetConsoleMode(handle, mode.value | 0x0001 | 0x0004)
    sys.exit(main(sys.argv[1:]))
