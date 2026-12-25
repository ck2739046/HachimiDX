import ctypes
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

from shared.layout import Layout
from shared.op_result import OpResult, err

from .cli import console_journal
from .cli.color import cyan, red
from .cli.console_icon import set_console_icon
from .cli.menu import Console
from .cli.pause import pause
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
    """批处理传入日志路径和可选操作 install / reinstall。"""

    if not args:
        print(bilingual("bootstrap.log.missing_path"))
        pause()
        return 1
    log = Path(args[0])

    layout = Layout.current()
    status = 0
    should_pause = True

    # 启动 logger
    # 第一条输出之前就要接管真实控制台，确保日志包含完整交互。
    try:
        journal = console_journal.ConsoleJournal(log)
        journal.start()
    except (ImportError, OSError, RuntimeError) as exc:
        message = bilingual("bootstrap.log.start_failed")
        print(f"{message} — {log} — {exc}")
        pause()
        return 1

    ui = Console(log, cursor_position=journal.cursor_position)
    try:
        # 打印启动时间戳
        print(datetime.now().strftime("%Y/%m/%d %H:%M:%S"))

        if sys.stdout.isatty():
            icon_result = set_console_icon(layout.main_icon)
            if not icon_result.is_ok:
                ui.diagnostic(icon_result)

        # 进入安装流程
        requested_action = args[1] if len(args) > 1 else None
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
        print(cyan(ui.tr("installer.log.path", path=log)))
        status = 1
    except Exception as exc:  # noqa: BLE001 — 入口统一记录意外异常和完整堆栈。
        failure = err(
            "Installer error", code="installer.workflow.unexpected_error", error_raw=exc
        )
        ui.notify(
            "event.installer.fatal", failure=failure, stack=traceback.format_exc()
        )
        status = 1

    finally:
        # 正常结束、菜单退出和异常中断都需要将最后几行日志写入文件。
        try:
            journal.finish()
        except (OSError, ValueError) as exc:
            ui.separator()
            message = bilingual("bootstrap.log.finish_failed")
            print(red(message) + f" — {log} — {exc!r}")
            status = 1
            should_pause = True

    if should_pause:
        pause(colored=True)
    return status


if __name__ == "__main__":
    ctypes.windll.kernel32.SetConsoleTitleW("HachimiDX Installer")
    sys.exit(main(sys.argv[1:]))
