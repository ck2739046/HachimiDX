import os
import re
import subprocess
import sys
import traceback
from datetime import datetime

from installer import session
from installer.cli.color import cyan, yellow
from installer.cli.console_icon import set_console_icon
from installer.cli.menu import Console
from installer.cli.pause import pause
from installer.install_log import InstallLog
from installer.locales import bilingual
from installer.session import CODE_LAUNCHED
from installer.workflow import Outcome, run
from shared.layout import Layout
from shared.op_result import OpResult, err, format_op_result


def _launch_app(layout: Layout, ui: Console) -> bool:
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


def _run_installation(
    layout: Layout, requested_action: str | None, ui: Console
) -> OpResult[Outcome]:
    # Windows Terminal 可以同时托管多个窗口。只给当前安装窗口设置项目图标。
    if sys.stdout.isatty():
        icon_result = set_console_icon(layout.main_icon, terminal_pid=os.getppid())
        if not icon_result.is_ok:
            return icon_result

    # 未指定 install 或 reinstall 时，由安装流程按发行类型决定是否询问操作。
    return run(layout, requested_action, ui)


def main(requested_action: str | None, journal: InstallLog) -> int:
    """在安装窗口中运行安装流程，处理主程序启动、错误展示和退出暂停。"""
    layout = Layout.current()
    ui = Console(layout.install_log, journal)

    # 默认按失败处理，保留窗口供用户查看诊断。正常返回时再决定是否直接关闭。
    exit_code = 1
    should_pause = True
    try:
        # 启动时间同时显示在横幅上方，并作为本次日志的第一行。
        start_time = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ui.line(start_time)

        install_result = _run_installation(layout, requested_action, ui)
        if not install_result.is_ok:
            # 图标初始化或安装失败，显示完整失败链和日志路径。
            ui.notify("event.installer.fatal", failure=install_result)
        elif install_result.value is Outcome.CANCELLED:
            # 安装前退出菜单或取消重装，暂停一次后正常退出。
            exit_code = 0
        elif install_result.value is Outcome.LAUNCH:
            # 依赖已安装完成。启动主程序失败时保留警告，安装仍算成功。
            if _launch_app(layout, ui):
                exit_code = CODE_LAUNCHED
                should_pause = False
            else:
                exit_code = 0
        else:
            # 安装完成后选择“否”或“退出”，直接关闭安装窗口。
            exit_code = 0
            should_pause = False

    except (KeyboardInterrupt, EOFError):
        # Ctrl+C 或输入流中断时，保留中断前的进度和诊断，返回失败码。
        ui.notify("installer.workflow.interrupted")
        log_message = ui.tr("installer.log.path", path=ui.log)
        ui.line(log_message, cyan)
    except Exception as exc:  # noqa: BLE001 — 入口统一记录意外异常和完整堆栈。
        failure = err(
            "Installer error", code="installer.workflow.unexpected_error", error_raw=exc
        )
        ui.notify(
            "event.installer.fatal", failure=failure, stack=traceback.format_exc()
        )

    # 最后一次下载进度也会写入草稿，写完后再检查日志是否完整。
    ui.finish_progress()
    if journal.failure is not None:
        # 直接打印，避免把写入错误再写回发生故障的日志。
        message = format_op_result(journal.failure, tr=bilingual)
        print(yellow(message))
        exit_code = 1
        should_pause = True

    # 所有分支在这里统一暂停，安装和日志同时失败时也只等一次按键。
    if should_pause:
        pause(colored=True)
    return exit_code


def _start() -> int:
    # BAT 的导入路径和启动器传来的会话标识只在入口使用，避免子进程继承。
    os.environ.pop("PYTHONPATH", None)
    session_name = os.environ.pop(session.RESULT_ENV, "")
    # 只接受启动器直接执行的脚本。会话名也用作目录名，使用前先校验格式。
    valid_session_name = re.fullmatch(r"installer-[0-9a-f]{32}", session_name)
    if __spec__ is not None or valid_session_name is None:
        sys.exit(bilingual("bootstrap.launcher.use_batch"))

    # 等启动器确认它已能等待本进程退出，再开始修改安装环境。
    session_dir = Layout.current().temp / session_name
    connection_result = session.connect(session_dir)
    if not connection_result.is_ok:
        message = format_op_result(connection_result, tr=bilingual)
        print(yellow(message))
        return 1

    try:
        exit_code_buffer = session.open_result_channel(session_name)
    except OSError as exc:
        failure = err(
            "Cannot open installer result",
            code="bootstrap.launcher.session_failed",
            error_raw=exc,
        )
        print(yellow(format_op_result(failure, tr=bilingual)))
        return 1

    with exit_code_buffer:
        requested_action = sys.argv[1] if len(sys.argv) > 1 else None
        journal = InstallLog(session_dir / "install_log.txt")
        exit_code = main(requested_action, journal)

        # 收尾和暂停结束后才写回结果。若中途关窗，共享内存保留默认失败码 1。
        exit_code_buffer[:] = exit_code.to_bytes(4, "little")
        return exit_code


if __name__ == "__main__":
    sys.exit(_start())
