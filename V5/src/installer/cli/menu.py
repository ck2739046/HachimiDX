import sys
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from shared.op_result import OpResult, format_op_result
from shared.receipt import Language

from ..backends.models import Choice, Report
from ..locales import bilingual, en_us, zh_cn
from .backend_menu import select
from .color import cyan, green, note_on_hint, red, yellow
from .console_input import quick_edit

# 默认用青色。版本和命令用 str 保留原文，不加 ANSI 颜色。
_MESSAGE_COLORS = {
    "installer.version.banner": str,
    "pip.command.display": str,
    "installer.encoder.recommended": green,
    "installer.workflow.completed": green,
    "installer.workflow.interrupted": yellow,
}


class Console:
    def __init__(
        self,
        log: Path,
        *,
        cursor_position: Callable[[], tuple[int, int] | None] | None = None,
    ) -> None:
        self.log = log
        self.text = en_us.TEXT  # 默认英语
        self._cursor_position = cursor_position
        self._after_separator = None
        self._line_open = False

    def tr(self, key: str, **params) -> str:
        if key.startswith("bootstrap."):
            return bilingual(key).format(**params)
        if key not in self.text:
            print(yellow(f"[i18n] {key}"))
        fallback_template = en_us.TEXT.get(key, key)  # 默认英语
        template = self.text.get(key, fallback_template)
        return template.format(**params)

    def separator(self) -> None:
        # pip 可能还没写 stdout 就报错或被中断。光标没动时复用命令下方的分隔线。
        cursor = self._cursor_position() if self._cursor_position else None
        if (
            cursor is not None
            and cursor == self._after_separator
            and not self._line_open
        ):
            return
        # 进度刷新和 pip 最后一行可能未换行。先结束当前行，再留一个空行。
        if self._line_open or (cursor is not None and cursor[0] != 0):
            print()
        self._line_open = False
        print("\n-----\n", flush=True)
        if self._cursor_position is not None:
            self._after_separator = self._cursor_position()

    def banner(self, path: Path) -> None:
        print()
        try:
            title = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            warning = bilingual("bootstrap.banner.read_failed")
            print(yellow(f"{warning} — {path} — {exc!r}"))
            print("HachimiDX")
        else:
            print(cyan(title.rstrip("\r\n")))

    def diagnostic(self, failure: OpResult, prefix: str = "") -> None:
        diagnostic = format_op_result(failure, tr=self.tr, prefix=prefix)
        print(yellow(diagnostic))

    def _print_progress(self, completed_bytes: int, total_bytes: int) -> None:
        # 服务端没有返回文件大小时，total_bytes 为 0，只显示已下载量。
        completed_mib = completed_bytes / 1024 / 1024
        message = self.tr("legacy_trt.download.downloaded_size", size=completed_mib)
        if total_bytes > 0:
            total_mib = total_bytes / 1024 / 1024
            percent = completed_bytes * 100 / total_bytes
            if completed_bytes < total_bytes:
                percent = min(percent, 99.9)
            message += self.tr(
                "legacy_trt.download.total_and_percent",
                total=total_mib,
                percent=percent,
            )

        # 回到本行开头刷新进度，避免每个数据块都打印一行。
        print("\r" + message, end="", flush=True)
        self._line_open = True

    def notify(self, code: str, *, failure: OpResult | None = None, **params) -> None:
        if code == "event.legacy_trt.download_progress":
            self._print_progress(params["completed"], params["total"])
            return

        if code == "event.pip.stderr":
            line = params["line"]
            if line.startswith("ERROR:"):
                # pip 仍在运行，最终结果可能是换源重试或非致命警告。
                self.separator()
            elif line.startswith("WARNING:"):
                body, newline, _ = line.partition("\n")
                line = yellow(body) + newline
            print(line, end="", flush=True)
            self._line_open = not line.endswith("\n")
            return

        self.separator()
        if failure is None:
            color = (
                green
                if code.endswith((".success", "_success"))
                else _MESSAGE_COLORS.get(code, cyan)
            )
            message = self.tr(code, **params)
            print(color(message))
            if code == "pip.command.display":
                # 后面由 pip 直接输出，提前分段。
                self.separator()
            return

        # 诊断已包含本次失败的译文时，不再重复打印标题。
        if code != "event.installer.fatal" and not any(
            issue.code == code for issue in failure.issues
        ):
            print(yellow(self.tr(code, **params)))
        self.diagnostic(failure)
        if "stack" in params:
            print(params["stack"], end="")

        # 换源时下一个命令紧随其后，日志路径只在最终结果处显示。
        if code not in ("pip.install.retry_mirror", "pip.upgrade.retry_mirror"):
            log_message = self.tr("installer.log.path", path=self.log)
            print(cyan(log_message))
        if code == "event.installer.fatal":
            self.separator()

    def choose(self, title, options, default_option_index=0, note="") -> int | None:
        """打印选择菜单，读取用户输入，校验后返回选中项的索引"""
        self.separator()
        print(title)
        print()
        self._print_options(
            self.text, options, default_option_index=default_option_index
        )
        if note:
            print(note)
            print()
        # 单个 option 的文本可能有多行
        # 此处 name 仅取第一行
        default_option = options[default_option_index]
        default_option_name = default_option.splitlines()[0]
        return self._ask(
            option_count=len(options),
            default_option_index=default_option_index,
            input_instruction=self.tr("menu.choice.default_hint"),
            input_prompt_msg=self.tr("menu.choice.input_prompt"),
            invalid_input_msg=self.tr("menu.choice.invalid_input"),
            default_option_selected_msg=self.tr(
                "menu.choice.default_selected", option=default_option_name
            ),
        )

    def choose_language(self) -> int | None:
        """选择语言专用菜单"""
        en, zh = en_us.TEXT, zh_cn.TEXT
        self.separator()
        for text in (en, zh):
            print(text["menu.language.title"])
            self._print_options(
                text,
                [
                    text["menu.language.simplified_chinese"],
                    text["menu.language.english"],
                ],
                default_option_index=0,
            )

        return self._ask(
            option_count=2,
            default_option_index=0,
            input_instruction=bilingual("menu.choice.default_hint"),
            input_prompt_msg=bilingual("menu.choice.input_prompt"),
            invalid_input_msg=bilingual("menu.choice.invalid_input"),
            default_option_selected_msg=zh["menu.choice.default_selected"].format(
                option=zh["menu.language.simplified_chinese"]
            ),
        )

    @staticmethod
    def _ask(
        option_count,
        default_option_index,
        *,
        input_instruction,
        input_prompt_msg,
        invalid_input_msg,
        default_option_selected_msg,
    ) -> int | None:
        """
        读取并校验输入, 返回选项索引
        选项 0 固定是 exit, 返回 None
        """
        print(input_instruction)
        input_prompt = yellow(input_prompt_msg + " -> ")
        while True:
            # 提问前先清空 Windows 控制台里已经排队但还没被读取的按键
            # 防止用户之前误按的键被菜单当成答案
            if sys.stdin.isatty() and sys.platform == "win32":
                import msvcrt

                while msvcrt.kbhit():
                    msvcrt.getch()
            with quick_edit():
                answer = input(input_prompt).strip()
            # 直接回车，选择默认选项
            if not answer:
                selected = green(default_option_selected_msg)
                print(note_on_hint(input_prompt, selected))
                return default_option_index
            # exit
            if answer == "0":
                return None
            # 输入了选项索引
            # 选项文本的索引从 1 开始, 返回值要减 1
            # 用户输入 1 其实是选择了 options[0]
            if answer in map(str, range(1, option_count + 1)):
                return int(answer) - 1
            # 输入无效
            print(red(invalid_input_msg))

    @staticmethod
    def _print_options(text, options, default_option_index) -> None:
        for index, option in enumerate(options):
            # 默认标记只跟在选项标题行后；多行选项的详情不受影响。
            marker = (
                green(text["menu.choice.default_marker"])
                if index == default_option_index
                else ""
            )
            first_line, newline, rest = option.partition("\n")
            # 打印的选项索引从 1 开始
            # 因为 0 是固定 exit
            print(f"{index + 1}. {first_line}{marker}{newline}{rest}")
        print("0. " + text["menu.choice.exit"] + "\n")

    def ask_language(self) -> Language | None:
        answer = self.choose_language()
        if answer is None:  # 用户选择了 exit
            return None
        self.text = (zh_cn.TEXT, en_us.TEXT)[answer]
        return (Language.ZH, Language.EN)[answer]

    def _yes_no(self, title: str, default: int = 0) -> bool | None:
        options = [self.tr("menu.choice.yes"), self.tr("menu.choice.no")]
        answer = self.choose(title, options, default)
        if answer is None:  # 用户选择了 exit
            return None
        return answer == 0  # 0 = yes, 1 = no

    def ask_enable_mirrors(self) -> bool | None:
        return self._yes_no(self.tr("menu.mirrors.enable_pypi_mirrors"))

    def ask_action(self) -> Literal["install", "reinstall"] | None:
        answer = self.choose(
            self.tr("menu.action.title"),
            [
                self.tr("menu.action.install_app"),
                self.tr("menu.action.reinstall_backend"),
            ],
        )
        if answer is None:  # 用户选择了 exit
            return None
        return ("install", "reinstall")[answer]

    def ask_confirm(self) -> bool | None:
        # 重装会卸载旧后端，直接按回车默认取消。
        warning = yellow(self.tr("menu.reinstall.remove_existing_warning"))
        question = self.tr("menu.reinstall.confirm")
        return self._yes_no(f"{warning}\n{question}", default=1)

    def ask_backend(self, reports: list[Report]) -> Choice | None:
        return select(self, reports)

    def ask_open_app(self) -> bool:
        # 安装已经完成，选 0 和选“否”都表示不启动主程序。
        return bool(self._yes_no(self.tr("menu.launch.confirm")))
