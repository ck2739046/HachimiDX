"""启动器与安装窗口之间的启动握手和 4 字节结果。"""

import _winapi
import mmap
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from shared.op_result import OpResult, err, ok

RESULT_ENV = "HACHIMIDX_INSTALLER_RESULT"
START_TIMEOUT = 30.0
# 已成功发起主程序启动。同步调用时 install.bat 会把这个值转成 0。
CODE_LAUNCHED = 273


def open_result_channel(name: str) -> mmap.mmap:
    """启动器和安装进程用同一个会话名打开 4 字节共享内存，只传递退出码。"""
    return mmap.mmap(-1, 4, tagname=name)


def connect(directory: Path) -> OpResult[None]:
    """只有启动器取得本进程的等待句柄后，才允许修改安装环境。"""
    try:
        # 先完整写入 PID，再改名为 ready，避免启动器读到空文件或部分数字。
        pending = directory / "starting"
        with pending.open("x", encoding="ascii") as stream:
            stream.write(str(os.getpid()))
        pending.rename(directory / "ready")

        # 启动器取得句柄后会创建 accepted。若它已清理目录，提前结束等待。
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            if (directory / "accepted").is_file():
                return ok()
            if not directory.is_dir():
                break
            time.sleep(0.03)
        return err(
            "Launcher timeout", code="bootstrap.launcher.timeout", error_raw=directory
        )
    except OSError as exc:
        return err(
            "Cannot join installer session",
            code="bootstrap.launcher.session_failed",
            error_raw=(directory, exc),
        )


def wait_for_entry(
    host: subprocess.Popen,
    directory: Path,
    exit_code_buffer: mmap.mmap,
    on_interrupt: Callable[[], None],
) -> OpResult[int]:
    """等安装进程退出后读取结果，只有启动握手受超时限制。"""
    ready = directory / "ready"
    deadline = time.monotonic() + START_TIMEOUT
    entry_handle = None
    try:
        while True:
            try:
                if entry_handle is None and not ready.is_file():
                    # 终端可把窗口转交给已有进程后返回 0，此时仍需等待 ready。
                    host_exit_code = host.poll()
                    if host_exit_code not in (None, 0):
                        return err(
                            "Windows Terminal failed",
                            code="bootstrap.launcher.open_window_failed",
                            error_raw=(host.args, host_exit_code),
                        )
                    if time.monotonic() >= deadline:
                        return err(
                            "Installer timeout",
                            code="bootstrap.launcher.timeout",
                            error_raw=(host.args, host_exit_code),
                        )
                    time.sleep(0.03)
                    continue

                if entry_handle is None:
                    # 先取得等待句柄，再允许安装进程继续，避免它先于握手结束。
                    entry_pid = int(ready.read_text(encoding="ascii"))
                    entry_handle = _winapi.OpenProcess(
                        _winapi.SYNCHRONIZE, False, entry_pid
                    )
                    (directory / "accepted").touch(exist_ok=False)

                # 每次最多等 200 毫秒，期间仍可响应调用方窗口的 Ctrl+C。
                wait_result = _winapi.WaitForSingleObject(entry_handle, 200)
                if wait_result == _winapi.WAIT_OBJECT_0:
                    break
            except KeyboardInterrupt:
                on_interrupt()

        exit_code = int.from_bytes(exit_code_buffer[:], "little")
        if exit_code not in (0, 1, CODE_LAUNCHED):
            return err(
                "Invalid installer result",
                code="bootstrap.launcher.session_failed",
                error_raw=exit_code,
            )
        return ok(exit_code)
    except (OSError, ValueError, OverflowError) as exc:
        return err(
            "Cannot wait for installer",
            code="bootstrap.launcher.session_failed",
            error_raw=(directory, exc),
        )
    finally:
        if entry_handle is not None:
            _winapi.CloseHandle(entry_handle)
