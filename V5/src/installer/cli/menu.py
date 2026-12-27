from typing import Literal

from shared.receipt import Language

from ..backends.models import Choice, Report
from ..locales import bilingual, en_us, zh_cn
from .backend_menu import select_backend
from .color import green, yellow
from .output import Output
from .selection import format_option_lines, select_option


class Console(Output):
    def _format_menu_hint(self, *, bilingual_menu: bool) -> str:
        if bilingual_menu:
            zh, en = zh_cn.TEXT, en_us.TEXT
            move = f"{zh['menu.choice.move']} / {en['menu.choice.move']}"
            enter = en["menu.choice.enter"]
            confirm = f"{zh['menu.choice.confirm']} / {en['menu.choice.confirm']}"
        else:
            move = self.tr("menu.choice.move")
            enter = self.tr("menu.choice.enter")
            confirm = self.tr("menu.choice.confirm")
        return yellow(f"  ↑ ↓ ← → : {move}    {enter} : {confirm}")

    def choose(
        self,
        title: str,
        options: list[str],
        default_option_index: int = 0,
        *,
        recommendation: str = "",
        warning: str = "",
        bilingual_menu: bool = False,
    ) -> int | None:
        """返回确认的选项索引。最后一项“退出”由菜单统一添加，选中时返回 None。"""
        self.separator()
        if warning:
            self.line(warning, yellow)
        self.line(title)
        self.line()

        # 语言菜单显示双语提示，之后使用用户选定的语言。
        if bilingual_menu:
            exit_label = (
                zh_cn.TEXT["menu.choice.exit"] + " / " + en_us.TEXT["menu.choice.exit"]
            )
        else:
            exit_label = self.tr("menu.choice.exit")
        labels = [*options, exit_label]
        hint = self._format_menu_hint(bilingual_menu=bilingual_menu)
        selected = select_option(
            labels,
            default_option_index,
            hint=hint,
            recommendation=recommendation,
        )

        # 只在确认后记录一次完整的选项和设备详情，包括选中“退出”时。
        lines = []
        for index, label in enumerate(labels):
            option_lines = format_option_lines(label, index == selected, preview=False)
            lines.extend(option_lines)

        # 推荐标记固定在第一个可用后端旁。只有屏幕上的标记需要着色。
        if recommendation:
            heading = lines[0] + "  "
            self._write(heading + recommendation, heading + green(recommendation))
            lines = lines[1:]
        self.line("\n".join(lines))

        if selected == len(options):
            return None
        return selected

    def ask_language(self) -> Language | None:
        en, zh = en_us.TEXT, zh_cn.TEXT
        answer = self.choose(
            f"{zh['menu.language.title']} / {en['menu.language.title']}",
            [
                f"{zh['menu.language.simplified_chinese']} / {en['menu.language.simplified_chinese']}",
                bilingual("menu.language.english"),
            ],
            bilingual_menu=True,
        )
        if answer is None:
            return None
        if answer == 0:
            self.text = zh_cn.TEXT
            return Language.ZH

        self.text = en_us.TEXT
        return Language.EN

    def _yes_no(
        self, title: str, default: int = 0, *, warning: str = ""
    ) -> bool | None:
        options = [self.tr("menu.choice.yes"), self.tr("menu.choice.no")]
        answer = self.choose(title, options, default, warning=warning)
        if answer is None:  # 退出时保留 None，交给提问方决定如何处理。
            return None
        return answer == 0  # 第一个选项是“是”，第二个选项是“否”。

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
        if answer is None:
            return None
        return ("install", "reinstall")[answer]

    def ask_confirm(self) -> bool | None:
        # 重装会卸载旧后端，直接按回车默认取消。
        warning = self.tr("menu.reinstall.remove_existing_warning")
        question = self.tr("menu.reinstall.confirm")
        return self._yes_no(question, default=1, warning=warning)

    def ask_backend(self, reports: list[Report]) -> Choice | None:
        return select_backend(self, reports)

    def ask_open_app(self) -> bool:
        # 安装已经完成，选“退出”和选“否”都表示不启动主程序。
        question = self.tr("menu.launch_app.confirm")
        return self._yes_no(question) is True
