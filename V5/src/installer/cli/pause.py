import sys

from ..locales import bilingual
from .color import yellow
from .console_input import wait_for_key


def pause(*, colored: bool = False) -> None:
    """交互窗口关闭前等待按键，重定向输入时跳过。"""
    if not sys.stdin.isatty():
        return

    # 启动器和控制台初始化失败时，窗口可能尚未启用 ANSI。
    prompt = bilingual("bootstrap.pause.press_any_key") + ". . ."
    if colored:
        prompt = yellow(prompt)
    print("\n" + prompt, flush=True)
    try:
        wait_for_key()
    except KeyboardInterrupt:
        # 已经完成日志收尾，此时 Ctrl+C 与其他按键效果相同。
        return
