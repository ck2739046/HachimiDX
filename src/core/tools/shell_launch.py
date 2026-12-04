import subprocess
from pathlib import Path

from ..schemas.op_result import OpResult, err, ok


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
    """
    # fmt: off
    try:
        wrapper = subprocess.Popen(
            [
                # 在新控制台窗口中启动，显式 cmd /c 执行完就关闭控制台
                "cmd", "/c", "start",
                # start 把紧跟其后的第一个带引号参数当作窗口标题
                # 标题传空串，让它跳过标题位
                # 若省略，脚本路径会被当成标题
                "",
                # 指定新窗口的工作目录
                "/d", str(work_dir or script.parent),
                # 真正要执行的命令，显式 cmd /c 承载脚本
                "cmd", "/c", str(script),
                # 脚本参数原样透传
                *(args or []),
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
