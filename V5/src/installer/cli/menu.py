import sys
from typing import Literal

from shared.receipt import Language

from ..backends.models import Choice, Report
from ..locales import bilingual, en_us, zh_cn
from .backend_menu import select
from .color import green, note_on_hint, red, yellow
from .console_input import quick_edit
from .output import Output


class Console(Output):
    def choose(self, title, options, default_option_index=0, note="") -> int | None:
        """打印选择菜单，读取用户输入，校验后返回选中项的索引"""
        self.separator()
        self.line(title)
        self.line()
        self._print_options(
            self.text, options, default_option_index=default_option_index
        )
        if note:
            self.line(note, green)
            self.line()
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
            self.line(text["menu.language.title"])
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

    def _ask(
        self,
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
            self.journal.append(input_prompt_msg + " -> " + answer)
            # 直接回车，选择默认选项
            if not answer:
                selected = green(default_option_selected_msg)
                print(note_on_hint(input_prompt, selected))
                self.journal.append(default_option_selected_msg)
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
            self.line(invalid_input_msg, red)

    def _print_options(self, text, options, default_option_index) -> None:
        for index, option in enumerate(options):
            # 默认标记只跟在选项标题行后；多行选项的详情不受影响。
            marker = (
                text["menu.choice.default_marker"]
                if index == default_option_index
                else ""
            )
            first_line, newline, rest = option.partition("\n")
            # 打印的选项索引从 1 开始
            # 因为 0 是固定 exit
            self._write(
                f"{index + 1}. {first_line}{marker}{newline}{rest}",
                f"{index + 1}. {first_line}{green(marker)}{newline}{rest}",
            )
        self.line("0. " + text["menu.choice.exit"] + "\n")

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
        self.line(self.tr("menu.reinstall.remove_existing_warning"), yellow)
        question = self.tr("menu.reinstall.confirm")
        return self._yes_no(question, default=1)

    def ask_backend(self, reports: list[Report]) -> Choice | None:
        return select(self, reports)

    def ask_open_app(self) -> bool:
        # 安装已经完成，选 0 和选“否”都表示不启动主程序。
        return bool(self._yes_no(self.tr("menu.launch.confirm")))
