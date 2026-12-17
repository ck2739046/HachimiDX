import sys
from pathlib import Path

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
        return self.text.get(key, en_us.TEXT.get(key, key)).format(**params)

    def banner(self, path):
        try:
            title = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(yellow(f"Warning / 警告 — {path} — {exc!r}"))
            print("HachimiDX")
        else:
            print(cyan(title))

    def diagnostic(self, failure, prefix=""):
        while failure is not None:
            if failure.issues:
                for issue in failure.issues:
                    print(prefix + self.tr(issue.code, **issue.params))
            elif failure.error_msg:
                print(prefix + failure.error_msg)
            if failure.error_raw is not None:
                print(prefix + repr(failure.error_raw))
            failure = failure.inner
            prefix += "  "

    def notify(self, code, *, failure=None, **params):
        if code == "progress":
            total, size = params["total"], params["size"]
            message = self.tr("downloaded", size=size / 2**20)
            if total:
                message += self.tr(
                    "of_total", total=total / 2**20, percent=size * 100 / total
                )
            print("\r" + message, end="", flush=True)
            return
        if failure is not None:
            if code != "diagnostic":
                print(yellow(f"\n{self.tr('warning')} — {self.tr(code, **params)}"))
            self.diagnostic(failure)
            print(self.tr("log", path=self.log))
            return
        color = (
            green
            if code in ("done", "encoder")
            else yellow
            if code == "retry"
            else cyan
        )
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

    def _yes_no(self, key, default=0):
        answer = self.choose(self.tr(key), [self.tr("yes"), self.tr("no")], default)
        return None if answer is None else answer == 0

    def mirrors(self):
        return self._yes_no("mirrors")

    def action(self):
        answer = self.choose(
            self.tr("action"), [self.tr("install"), self.tr("reinstall")]
        )
        return None if answer is None else ("install", "reinstall")[answer]

    def confirm(self):
        return self._yes_no("confirm", default=1)

    def backend(self, reports):
        return select(self, reports)

    def open_app(self):
        return bool(self._yes_no("launch"))
