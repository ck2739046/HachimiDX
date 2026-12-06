"""在独立控制台中启动脚本，并尽量使用 Windows Terminal。"""

import os
import shutil
import subprocess
from pathlib import Path

from ..schemas.op_result import OpResult, err, ok

# 从 PATH 查找 Windows Terminal 时尝试的名字
_WT_EXE_NAMES = ("wt.exe", "wt")


def _find_windows_terminal() -> str | None:
    """
    查找 Windows Terminal 的启动器 (wt.exe)。

    先查 PATH（WindowsApps 下的执行别名通常已在 PATH 中），
    再直接查 %LOCALAPPDATA%\\Microsoft\\WindowsApps，兼容 PATH 被裁剪的环境。
    找不到时返回 None，调用方退回系统默认的控制台宿主。
    """
    for name in _WT_EXE_NAMES:
        executable = shutil.which(name)
        if executable:
            return executable

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        alias = Path(local_app_data) / "Microsoft" / "WindowsApps" / "wt.exe"
        if alias.is_file():
            return str(alias)
    return None


def launch_console_script(
    script: Path,
    work_dir: Path | None = None,
    args: list[str] | None = None,
) -> OpResult[None]:
    """
    在独立控制台中启动脚本，并使脚本脱离本进程的进程树。

    主程序退出后 watchdog.cleanup() 会强杀主进程的所有后代进程，
    因此这里经 `cmd /c start` 转手：脚本的父进程是包装 cmd 而非本进程，
    包装 cmd 退出后 psutil 的祖先链即断裂，脚本不再被视为后代。

    窗口宿主优先使用 Windows Terminal：从程序里用 `cmd /c start` 新建控制台时，
    系统不会把窗口接管到 Windows Terminal，而是打开旧的 conhost（实测即使已把
    Windows Terminal 设为默认终端也一样）；显式启动 wt.exe 才能像双击 BAT 那样
    得到新终端窗口。未安装 Windows Terminal 时保持原有行为（系统默认控制台宿主）。
    """
    # 统一的工作目录：脚本所在目录
    work_dir = work_dir or script.parent

    # fmt: off
    # 真正要执行的命令：cmd /c 承载脚本，脚本参数原样透传
    command = ["cmd", "/c", str(script), *(args or [])]

    terminal = _find_windows_terminal()
    if terminal:
        command = [
            # 固定在新窗口打开
            terminal, "-w", "-1",
            # 指定新窗口的工作目录，与 start /d 保持一致
            "-d", str(work_dir),
            *command,
        ]

    try:
        wrapper = subprocess.Popen(
            [
                # 在新窗口/控制台中启动，显式 cmd /c 执行完就关闭窗口
                "cmd", "/c", "start",
                # start 把紧跟其后的第一个带引号参数当作窗口标题
                # 标题传空串，让它跳过标题位
                # 若省略，脚本路径会被当成标题
                "",
                # 指定新窗口的工作目录
                "/d", str(work_dir),
                # 真正要执行的命令
                *command,
            ],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        return err("Failed to launch console script.", error_raw=e)
    # fmt: on
    # 必须等包装 cmd 退出，否则脚本仍是本进程的后代，会被 watchdog 杀掉
    try:
        wrapper.wait(timeout=10)
    except subprocess.TimeoutExpired as e:
        wrapper.kill()
        return err(
            "Failed to launch console script: wrapper process timed out.",
            error_raw=e,
        )
    if wrapper.returncode != 0:
        return err(
            "Failed to launch console script: wrapper process exited with non-zero code.",
            error_raw=f"wrapper cmd returncode={wrapper.returncode}",
        )
    return ok()
