import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from shared.layout import Layout
from shared.op_result import err

from .cli.color import red
from .cli.menu import Console
from .workflow import run

LAUNCHED = 273


def launch(layout, ui):
    exe = layout.root / "HachimiDX.exe"
    ui.notify("launching")
    try:
        subprocess.Popen([str(exe)], cwd=layout.root)
    except OSError as exc:
        ui.notify(
            "launch_failed", path=exe, failure=err("Launch failed", error_raw=exc)
        )
        return 0
    return LAUNCHED


def main(args):
    if not args:
        print("Missing log path / 缺少日志路径")
        return 1
    log = Path(args[0])
    ui = Console(log)
    layout = Layout.current()
    status = 0
    try:
        from .cli.console_journal import ConsoleJournal

        journal = ConsoleJournal(log)
        journal.start()
    except (ImportError, OSError, RuntimeError) as exc:
        print(f"Cannot start console log / 无法启动控制台日志 — {log} — {exc}")
        return 1

    try:
        print(datetime.now().astimezone().isoformat(timespec="seconds"))
        result = run(layout, args[1] if len(args) > 1 else None, ui)
        if not result.is_ok:
            print(red(ui.tr("log", path=log)))
            ui.diagnostic(result)
            status = 1
        elif result.value:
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
        try:
            journal.finish()
        except (OSError, ValueError) as exc:
            print(f"Log error / 日志错误 — {log} — {exc!r}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
