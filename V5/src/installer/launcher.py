"""在独立控制台中启动安装器，等待安装器退出。"""

import ctypes
import subprocess
import sys
from pathlib import Path

from shared.op_result import err, format_op_result

from .cli.color import yellow
from .cli.pause import pause
from .locales import bilingual


def main(args: list[str]) -> int:
    # 双击时启动器使用无窗口的 pythonw.exe，交互安装器始终使用 python.exe。
    executable = Path(sys.executable)
    cmd = [str(executable.with_name("python.exe")), "-u", "-m", "installer", *args]
    try:
        child = subprocess.Popen(
            cmd,
            cwd=Path(__file__).resolve().parents[1],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
    except OSError as exc:
        failure = err(
            "Cannot open installer window",
            code="bootstrap.launcher.open_window_failed",
            error_raw=(cmd, exc),
        )
        message = format_op_result(failure, tr=bilingual)
        if executable.name.lower() == "pythonw.exe":
            ctypes.windll.user32.MessageBoxW(None, message, "HachimiDX Installer", 0x10)
        else:
            print(yellow(message))
            pause()
        return 1

    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:
            # 原窗口的 Ctrl+C 不会传到安装窗口，仍需等待它结束。
            print(bilingual("bootstrap.launcher.interrupt_hint"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
