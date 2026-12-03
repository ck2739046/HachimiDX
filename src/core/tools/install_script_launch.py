"""install/install.bat 的操作参数与启动封装。"""

from pathlib import Path

from .shell_launch import launch_console_script

# 与 install/script/main.py 的 ACTION_INSTALL / ACTION_REINSTALL_BACKEND 保持一致
INSTALL_ACTION_INSTALL = "install"
INSTALL_ACTION_REINSTALL_BACKEND = "reinstall"

_VALID_ACTIONS = (INSTALL_ACTION_INSTALL, INSTALL_ACTION_REINSTALL_BACKEND)


def launch_install_script(script: Path, action: str) -> bool:
    """
    以指定操作参数启动安装脚本。

      - INSTALL_ACTION_INSTALL：全新安装
      - INSTALL_ACTION_REINSTALL_BACKEND：重新安装推理后端

    action 无效时不启动任何进程并返回 False。
    """
    if action not in _VALID_ACTIONS:
        return False
    return launch_console_script(script, args=[action])
