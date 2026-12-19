import sys
from pathlib import Path

from shared.op_result import format_op_result
from shared.receipt import Language

from ..locales import en_us, zh_cn
from .backend_menu import select
from .color import cyan, green, note_on_hint, red, yellow


class Console:
    def __init__(self, log: Path):
        self.log = log
        self.text = zh_cn.TEXT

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

    def choose(self, title, options, default=0, note="", bilingual=False):
        print("\n-----\n")
        if bilingual:
            print(en_us.TEXT["language"])
            self._options(en_us.TEXT, [en_us.TEXT["zh"], en_us.TEXT["en"]], default)
        print(title)
        self._options(self.text, options, default)
        if note:
            print(note)

        def prompt(key):
            return (en_us.TEXT[key] + " / " if bilingual else "") + self.tr(key)

        print(prompt("hint"))
        hint = yellow(prompt("prompt") + " -> ")
        while True:
            if sys.stdin.isatty() and sys.platform == "win32":
                import msvcrt

                while msvcrt.kbhit():
                    msvcrt.getch()
            answer = input(hint).strip()
            if not answer:
                print(
                    note_on_hint(
                        hint,
                        self.tr("selected", option=options[default].splitlines()[0]),
                    )
                )
                return default
            if answer == "0":
                return None
            if answer in map(str, range(1, len(options) + 1)):
                return int(answer) - 1
            print(red(prompt("invalid")))

    @staticmethod
    def _options(text, options, default):
        for index, option in enumerate(options):
            marker = text["default"] if index == default else ""
            print(f"{index + 1}. {option}{marker}")
        print("0. " + text["exit"] + "\n")

    def language(self):
        answer = self.choose(
            self.tr("language"), [self.tr("zh"), self.tr("en")], bilingual=True
        )
        if answer is not None:
            self.text = (zh_cn.TEXT, en_us.TEXT)[answer]
            return (Language.ZH, Language.EN)[answer]
        return None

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
