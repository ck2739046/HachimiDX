import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from shared.layout import Layout
from shared.op_result import OpResult, err

from .cli.color import red
from .cli.menu import Console
from .workflow import run

# 通知 install.bat 跳过 pause，让用户直接进入主程序。
LAUNCHED = 273


def launch(layout: Layout, ui: Console) -> int:
    exe = layout.root / "HachimiDX.exe"
    ui.notify("launching")
    try:
        subprocess.Popen([str(exe)], cwd=layout.root)
    except OSError as exc:
        # 依赖已安装成功，启动失败只需提示用户。
        failure = err("Launch failed", error_raw=exc)
        ui.notify("launch_failed", path=exe, failure=failure)
        return 0
    return LAUNCHED


def main(args: list[str]) -> int:
    """批处理传入日志路径和可选操作 install / reinstall。"""

    if not args:
        print("Missing log path / 缺少日志路径")
        return 1
    log = Path(args[0])

    ui = Console(log)
    layout = Layout.current()
    status = 0

    # 启动 logger
    # 第一条输出之前就要接管真实控制台，确保日志包含完整交互。
    try:
        from .cli.console_journal import ConsoleJournal

        journal = ConsoleJournal(log)
        journal.start()
    except (ImportError, OSError, RuntimeError) as exc:
        print(f"Cannot start console log / 无法启动控制台日志 — {log} — {exc}")
        return 1

    try:
        # 打印启动时间戳
        started_at = datetime.now().astimezone()
        print(started_at.isoformat(timespec="seconds"))

        # 进入安装流程
        requested_action = args[1] if len(args) > 1 else None
        result: OpResult[bool] = run(layout, requested_action, ui)

        # 处理安装结果
        if not result.is_ok:
            # 安装失败，打印日志路径和诊断信息
            print(red(ui.tr("log", path=log)))
            ui.diagnostic(result)
            status = 1
        elif result.value:
            # 安装成功并且用户选择启动 HachimiDX
            status = launch(layout, ui)

    except (KeyboardInterrupt, EOFError):
        print(red(ui.tr("interrupted")))
        print(ui.tr("log", path=log))
        status = 1
    except Exception as exc:
        failure = err("Installer error", code="unexpected", error_raw=exc)
        ui.diagnostic(failure)
        logging.getLogger(__name__).exception(ui.tr("log", path=log))
        status = 1

    finally:
        # 正常结束、菜单退出和异常中断都需要将最后几行日志写入文件。
        try:
            journal.finish()
        except (OSError, ValueError) as exc:
            print(f"Log error / 日志错误 — {log} — {exc!r}")
            status = 1

    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
