"""通过随包的 Windows Terminal 打开独立安装窗口并发布日志。"""

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile
from uuid import uuid4

from installer import session
from installer.cli.color import yellow
from installer.cli.pause import pause
from installer.install_log import prepare_log, publish_log
from installer.locales import bilingual
from shared.layout import Layout
from shared.op_result import OpResult, err, format_op_result, ok


def _build_terminal_command(layout: Layout, args: list[str]) -> OpResult[list[str]]:
    # 只允许省略操作或传入单个操作名，避免把多余的参数传给终端。
    if args and (len(args) != 1 or args[0] not in ("install", "reinstall")):
        return err(
            "Invalid installer arguments",
            code="bootstrap.launcher.invalid_arguments",
            error_raw=args,
        )

    src_dir = layout.root / "src"
    terminal_dir = layout.assets / "terminal"
    terminal_exe = terminal_dir / "WindowsTerminal.exe"
    entry_script = src_dir / "installer/entry.py"
    python_exe = layout.main_python_exe

    # 缺少 .portable 时终端可能读取用户的个人配置，开窗前一并检查。
    required_files = (
        terminal_exe,
        terminal_dir / "OpenConsole.exe",
        terminal_dir / "resources.pri",
        terminal_dir / ".portable",
        terminal_dir / "settings/settings.json",
        python_exe,
        layout.main_icon,
        entry_script,
    )
    for path in required_files:
        if not path.is_file():
            return err(
                "Missing installer file",
                code="bootstrap.launcher.missing_file",
                error_raw=path,
            )

    # 已有的终端进程可能从其他目录启动，Python 和脚本都用绝对路径。
    # fmt: off
    command = [
        str(terminal_exe),
        "-w", "new",              # 为每次安装单独开窗
        "new-tab",
        "--inheritEnvironment",   # 将本次会话标识传给安装进程
        "-p", "HachimiDX",
        "-d", str(src_dir),
        str(python_exe), "-u", str(entry_script),
        *args,
    ]
    # fmt: on
    return ok(command)


def _run_terminal(
    layout: Layout, command: list[str], session_dir: Path, windowless: bool
) -> OpResult[int]:
    def on_interrupt() -> None:
        # 调用方终端的 Ctrl+C 不会中断独立窗口中的安装，仍需等待它结束。
        if not windowless:
            print(bilingual("bootstrap.launcher.interrupt_hint"))

    env = dict(os.environ, TEMP=str(layout.temp), TMP=str(layout.temp))
    env[session.RESULT_ENV] = session_dir.name
    try:
        # 在开窗前确认便携设置目录能创建状态文件。
        with TemporaryFile(dir=layout.assets / "terminal/settings"):
            pass
        # 先写入默认失败码。提前关窗时，安装进程可能来不及写回结果。
        with session.open_result_channel(session_dir.name) as exit_code_buffer:
            exit_code_buffer[:] = (1).to_bytes(4, "little")
            host = subprocess.Popen(command, cwd=layout.root / "src", env=env)
            entry_result = session.wait_for_entry(
                host, session_dir, exit_code_buffer, on_interrupt
            )

            # 独立宿主通常随窗口退出。共用宿主可以继续服务其他窗口。
            try:
                host.wait(timeout=0.25)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                pass
            return entry_result
    except OSError as exc:
        return err(
            "Cannot open Windows Terminal",
            code="bootstrap.launcher.open_window_failed",
            error_raw=(command, exc),
        )


def _run_session(layout: Layout, args: list[str], windowless: bool) -> OpResult[int]:
    """启动一次安装，等写入结束后发布日志，最后清理本次会话目录。"""
    command_result = _build_terminal_command(layout, args)
    if not command_result.is_ok:
        return command_result
    command = command_result.value

    # 目录名同时用作共享内存名。多个窗口各自写草稿，正式日志路径共用。
    session_dir = layout.temp / f"installer-{uuid4().hex}"
    draft = session_dir / "install_log.txt"
    try:
        session_dir.mkdir(parents=True)
        prepare_result = prepare_log(draft, layout.install_log)
        if not prepare_result.is_ok:
            session_dir.rmdir()
            return prepare_result

        # is_ok 表示能否取得退出码。安装失败并返回 1 时仍要发布诊断。
        entry_result = _run_terminal(layout, command, session_dir, windowless)
        for name in ("starting", "ready", "accepted"):
            (session_dir / name).unlink(missing_ok=True)

        # 启动失败且没有输出时，保留旧日志并直接报告启动错误。
        if not entry_result.is_ok and draft.stat().st_size == 0:
            draft.unlink()
            session_dir.rmdir()
            return entry_result

        # 发布失败时保留草稿。若等待进程也失败，将两个错误一并交给入口。
        publish_result = publish_log(draft, layout.install_log)
        if not publish_result.is_ok:
            if entry_result.is_ok:
                return publish_result
            return err(
                publish_result.error_msg,
                issues=publish_result.issues,
                error_raw=publish_result.error_raw,
                inner=entry_result,
            )

        session_dir.rmdir()
        return entry_result
    except OSError as exc:
        return err(
            "Cannot prepare or clean up installer session",
            code="bootstrap.log.start_failed",
            error_raw=(layout.temp, session_dir, layout.install_log, exc),
        )


def main(args: list[str]) -> int:
    # 双击 BAT 时 pythonw 没有调用方控制台，启动和日志错误需用对话框展示。
    windowless = Path(sys.executable).name.lower() == "pythonw.exe"
    result = _run_session(Layout.current(), args, windowless)
    if not result.is_ok:
        message = format_op_result(result, tr=bilingual)
        if windowless:
            ctypes.windll.user32.MessageBoxW(None, message, "HachimiDX Installer", 0x10)
        else:
            print(yellow(message))
            pause()
        return 1

    return result.value


if __name__ == "__main__":
    # 直接执行脚本时 __spec__ 为 None，用 -m 运行时由 Python 填入模块信息。
    if __spec__ is not None:
        sys.exit(bilingual("bootstrap.launcher.use_batch"))
    sys.exit(main(sys.argv[1:]))
