import sys
from pathlib import Path

from shared.op_result import format_op_result
from shared.receipt import Language

from ..backends.models import Choice
from ..locales import en_us, zh_cn
from .backend_menu import select
from .color import cyan, green, note_on_hint, red, yellow


class Console:
    def __init__(self, log: Path):
        self.log = log
        self.text = en_us.TEXT  # 默认英语

    def tr(self, key, **params):
        if key not in self.text:
            print(yellow(f"[i18n] {key}"))
        fallback_template = en_us.TEXT.get(key, key)  # 默认英语
        template = self.text.get(key, fallback_template)
        return template.format(**params)

    def banner(self, path) -> None:
        try:
            title = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(yellow(f"Warning / 警告 — {path} — {exc!r}"))
            print("HachimiDX")
        else:
            print(cyan(title))

    def diagnostic(self, failure, prefix="") -> None:
        formatted_diagnostic = format_op_result(failure, tr=self.tr, prefix=prefix)
        print(formatted_diagnostic)

    def notify(self, code, *, failure=None, **params) -> None:
        # 打印进度
        if code == "progress":
            total_byte, completed_byte = params["total"], params["completed"]
            completed_mb = completed_byte / 1024 / 1024  # byte -> kb -> mb
            message = self.tr("downloaded", size=completed_mb)
            if total_byte:
                total_mb = total_byte / 1024 / 1024  # byte -> kb -> mb
                percent = completed_byte * 100 / total_byte
                message += self.tr(
                    "of_total",
                    total=total_mb,
                    percent=percent,
                )
            print("\r" + message, end="", flush=True)
            return

        # 打印错误诊断
        if failure is not None:
            # (可选) 多打印一条警告标题
            if code != "diagnostic":
                print(yellow(f"\n{self.tr('warning')} — {self.tr(code, **params)}"))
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
        print(color("\n" + self.tr(code, **params)))

    def choose(self, title, options, default_option_index=0, note="") -> int | None:
        """打印选择菜单，读取用户输入，校验后返回选中项的索引"""
        print("\n-----\n")
        print(title)
        self._print_options(
            self.text, options, default_option_index=default_option_index
        )
        if note:
            print(note)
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
        print("\n-----\n")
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
        answer = self.choose(self.tr(key), [self.tr("yes"), self.tr("no")], default)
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
        return self._yes_no("confirm", default=1)

    def ask_backend(self, reports) -> Choice | None:
        return select(self, reports)

    def ask_open_app(self) -> bool:
        # 用户选择退出，也返回 False
        return bool(self._yes_no("launch"))
