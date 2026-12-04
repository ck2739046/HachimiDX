"""install/install.bat 的操作参数与启动封装。"""

from enum import Enum
from pathlib import Path

from ..schemas.op_result import OpResult, err
from .shell_launch import launch_console_script


class InstallAction(Enum):
    """安装脚本支持的操作。

    新增操作时只需在这里加成员，调用方统一使用 ``InstallAction.XXX``，
    不需要增加新的 import。
    """

    INSTALL = "install"
    REINSTALL_BACKEND = "reinstall"


def launch_install_script(script: Path, action: InstallAction) -> OpResult[None]:
    """
    以指定操作参数启动安装脚本。

    action 无效时不启动任何进程并返回 False。
    """
    if not isinstance(action, InstallAction):
        return err(f"Invalid install action: {action!r}")
    return launch_console_script(script, args=[action.value])
