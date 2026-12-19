import sys
from collections.abc import Callable
from pathlib import Path

from shared.op_result import OpResult, format_op_result
from shared.receipt import Language

from ..backends.models import Choice, Report
from ..locales import en_us, zh_cn
from .backend_menu import select
from .color import cyan, green, note_on_hint, red, yellow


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

    def tr(self, key: str, **params) -> str:
        if key not in self.text:
            print(yellow(f"[i18n] {key}"))
        fallback_template = en_us.TEXT.get(key, key)  # 默认英语
        template = self.text.get(key, fallback_template)
        return template.format(**params)

    def separator(self) -> None:
        # pip 可能还没写 stdout 就报错或被中断。光标没动时复用命令下方的分隔线。
        if (
            self._cursor_position is not None
            and self._after_separator is not None
            and self._cursor_position() == self._after_separator
        ):
            return
        print("\n-----\n", flush=True)
        if self._cursor_position is not None:
            self._after_separator = self._cursor_position()

    def banner(self, path: Path) -> None:
        print()
        try:
            title = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(yellow(f"Warning / 警告 — {path} — {exc!r}"))
            print("HachimiDX")
        else:
            print(cyan(title))

    def diagnostic(self, failure: OpResult, prefix: str = "") -> None:
        formatted_diagnostic = format_op_result(failure, tr=self.tr, prefix=prefix)
        print(formatted_diagnostic)

    def _print_progress(self, completed_bytes: int, total_bytes: int) -> None:
        # 服务端没有返回文件大小时，total_bytes 为 0，只显示已下载量。
        completed_mib = completed_bytes / 1024 / 1024
        message = self.tr("downloaded", size=completed_mib)
        if total_bytes > 0:
            total_mib = total_bytes / 1024 / 1024
            percent = completed_bytes * 100 / total_bytes
            message += self.tr("of_total", total=total_mib, percent=percent)

        # 回到本行开头刷新进度，避免每个数据块都打印一行。
        print("\r" + message, end="", flush=True)

    def notify(self, code: str, *, failure: OpResult | None = None, **params) -> None:
        if code == "progress":
            self._print_progress(params["completed"], params["total"])
            return

        if code == "pip_stderr":
            line = params["line"]
            if line.startswith("ERROR:"):
                self.separator()
                line = red(line)
            elif line.startswith("WARNING:"):
                line = yellow(line)
            print(line, end="", flush=True)
            return

        self.separator()
        # 打印错误诊断
        if failure is not None:
            # (可选) 多打印一条警告标题
            if code != "diagnostic":
                warning_title = self.tr("warning")
                message = self.tr(code, **params)
                print(yellow(f"{warning_title} — {message}"))
            # 打印错误诊断信息
            self.diagnostic(failure)
            # 打印日志路径
            print(self.tr("log", path=self.log))
            return

        # 打印普通消息
        if code in ("done", "encoder"):
            color = green
        elif code == "retry":
            color = yellow
        else:
            color = cyan
        message = self.tr(code, **params)
        print(color(message))
        if code == "command":
            # 下一段由 pip 直接写到控制台。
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
            input_instruction=self.tr("hint"),
            input_prompt_msg=self.tr("prompt"),
            invalid_input_msg=self.tr("invalid"),
            default_option_selected_msg=self.tr("selected", option=default_option_name),
        )

    def choose_language(self) -> int | None:
        """选择语言专用菜单"""
        en, zh = en_us.TEXT, zh_cn.TEXT
        self.separator()
        for text in (en, zh):
            print(text["language"])
            self._print_options(text, [text["zh"], text["en"]], default_option_index=0)

        return self._ask(
            option_count=2,
            default_option_index=0,
            input_instruction=f"{en['hint']} / {zh['hint']}",
            input_prompt_msg=f"{en['prompt']} / {zh['prompt']}",
            invalid_input_msg=f"{en['invalid']} / {zh['invalid']}",
            default_option_selected_msg=zh["selected"].format(option=zh["zh"]),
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
            # 读取用户输入
            answer = input(input_prompt).strip()
            # 直接回车，选择默认选项
            if not answer:
                print(note_on_hint(input_prompt, default_option_selected_msg))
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
            # 默认选项后面增加 marker 提示
            marker = text["default"] if index == default_option_index else ""
            # 打印的选项索引从 1 开始
            # 因为 0 是固定 exit
            print(f"{index + 1}. {option}{marker}")
        print("0. " + text["exit"] + "\n")

    def ask_language(self) -> Language | None:
        answer = self.choose_language()
        if answer is None:  # 用户选择了 exit
            return None
        self.text = (zh_cn.TEXT, en_us.TEXT)[answer]
        return (Language.ZH, Language.EN)[answer]

    def _yes_no(self, key, default=0) -> bool | None:
        options = [self.tr("yes"), self.tr("no")]
        answer = self.choose(self.tr(key), options, default)
        if answer is None:  # 用户选择了 exit
            return None
        return answer == 0  # 0 = yes, 1 = no

    def ask_enable_mirrors(self) -> bool | None:
        return self._yes_no("pypi_mirrors")

    def ask_action(self) -> str | None:
        answer = self.choose(
            self.tr("action"), [self.tr("install"), self.tr("reinstall")]
        )
        if answer is None:  # 用户选择了 exit
            return None
        return ("install", "reinstall")[answer]

    def ask_confirm(self) -> bool | None:
        # 重装会卸载旧后端，直接按回车默认取消。
        return self._yes_no("confirm", default=1)

    def ask_backend(self, reports: list[Report]) -> Choice | None:
        return select(self, reports)

    def ask_open_app(self) -> bool:
        # 安装已经完成，选 0 和选“否”都表示不启动主程序。
        return bool(self._yes_no("launch"))
