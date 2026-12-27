"""安装器的持久输出。终端负责着色，安装日志接收同一份未着色的文本。"""

import sys
from collections.abc import Callable
from pathlib import Path

from shared.op_result import OpResult, format_op_result

from ..install_log import InstallLog
from ..locales import bilingual, en_us
from .color import cyan, green, yellow

# 默认用青色。版本和命令用 str 保留原文，不加 ANSI 颜色。
_MESSAGE_COLORS = {
    "installer.version.banner": str,
    "pip.command.display": str,
    "installer.encoder.recommended": green,
    "installer.workflow.completed": green,
    "installer.workflow.interrupted": yellow,
}


class Output:
    def __init__(self, log: Path, journal: InstallLog) -> None:
        # 提示用户的是正式日志路径，本次运行期间实际写入的是独立草稿。
        self.log = log
        self.journal = journal
        self.text = en_us.TEXT
        self._last_progress_line = ""

    def finish_progress(self) -> None:
        """换段、失败或中断时只保留最后一次下载进度。"""
        if self._last_progress_line:
            self.journal.append(self._last_progress_line)
            self._last_progress_line = ""
            print()

    def _write(self, text: str, screen: str) -> None:
        # 上一个下载步骤可能还停在回车刷新的那一行，先将它写入日志并换行。
        self.finish_progress()
        self.journal.append(text)
        # Windows 控制台的长诊断分块写入，日志保留完整文本。
        for offset in range(0, len(screen), 4096):
            sys.stdout.write(screen[offset : offset + 4096])
        print(flush=True)

    def line(self, text: str = "", color: Callable[[str], str] = str) -> None:
        self._write(text, color(text))

    def tr(self, key: str, **params) -> str:
        # 启动失败时可能还没选语言，这类提示始终同时显示英文和中文。
        if key.startswith("bootstrap."):
            return bilingual(key).format(**params)
        if key not in self.text:
            self.line(f"[i18n] {key}", yellow)
        fallback_template = en_us.TEXT.get(key, key)  # 默认英语
        template = self.text.get(key, fallback_template)
        return template.format(**params)

    def separator(self) -> None:
        self.line("\n-----\n")

    def banner(self, path: Path) -> None:
        self.line()
        try:
            title = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            warning = bilingual("bootstrap.banner.read_failed")
            self.line(f"{warning} — {path} — {exc!r}", yellow)
            self.line("HachimiDX")
        else:
            self.line(title.rstrip("\r\n"), cyan)

    def diagnostic(self, failure: OpResult, prefix: str = "") -> None:
        self.line(format_op_result(failure, tr=self.tr, prefix=prefix), yellow)

    def _show_download_progress(self, completed_bytes: int, total_bytes: int) -> None:
        # 服务端没有返回文件大小时，total_bytes 为 0，只显示已下载量。
        completed_mib = completed_bytes / 1024 / 1024
        message = self.tr("legacy_trt.download.downloaded_size", size=completed_mib)
        if total_bytes > 0:
            total_mib = total_bytes / 1024 / 1024
            percent = completed_bytes * 100 / total_bytes
            if completed_bytes < total_bytes:
                # 保留一位小数时，避免最后一块还没收到就显示 100.0%。
                percent = min(percent, 99.9)
            message += self.tr(
                "legacy_trt.download.total_and_percent",
                total=total_mib,
                percent=percent,
            )

        # 回到本行开头刷新进度，避免每个数据块都打印一行。
        print("\r" + message, end="", flush=True)
        self._last_progress_line = message

    def notify(self, code: str, *, failure: OpResult | None = None, **params) -> None:
        # 进度刷新和 pip 结束事件都属于当前步骤，不插入新的分隔线。
        if code == "event.legacy_trt.download_progress":
            self._show_download_progress(params["completed"], params["total"])
            return
        if code == "event.pip.finished":
            # 终端已经显示过 pip 原生输出，返回码与明细缺失提示只追加到日志。
            if not params["has_details"]:
                self.journal.append(self.tr("pip.command.no_details"))
            status_message = self.tr("pip.command.status", status=params["status"])
            self.journal.append(status_message)
            return

        self.separator()
        if failure is None:
            if code.endswith((".success", "_success")):
                color = green
            else:
                color = _MESSAGE_COLORS.get(code, cyan)
            message = self.tr(code, **params)
            self.line(message, color)
            if code == "pip.command.display":
                # 后面由 pip 直接输出，提前分段。
                self.separator()
            return

        # 最终失败直接展示失败链。普通警告只在诊断缺少对应提示时补上标题。
        is_fatal = code == "event.installer.fatal"
        has_title = any(issue.code == code for issue in failure.issues)
        if not is_fatal and not has_title:
            self.line(self.tr(code, **params), yellow)
        self.diagnostic(failure)
        if "stack" in params:
            self.line(params["stack"].rstrip("\r\n"))

        # 换源时下一个命令紧随其后，日志路径只在最终结果处显示。
        if code not in ("pip.install.retry_mirror", "pip.upgrade.retry_mirror"):
            log_message = self.tr("installer.log.path", path=self.log)
            self.line(log_message, cyan)
        if is_fatal:
            self.separator()
