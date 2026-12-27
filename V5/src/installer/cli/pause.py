import ctypes
import msvcrt
import sys

from ..locales import bilingual
from .color import yellow


def read_key() -> str:
    # 功能键和方向键会返回两个字符，避免把扫描码留给下一次输入。
    key = msvcrt.getwch()
    if key in ("\x00", "\xe0"):
        key += msvcrt.getwch()
    return key


def _has_console_input() -> bool:
    # Windows 的 NUL 设备也会通过 isatty，不能在重定向到 NUL 时等待按键。
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    mode = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))


def pause(*, colored: bool = False) -> None:
    """交互窗口关闭前等待按键，重定向输入时跳过。"""
    if not _has_console_input():
        return

    # 启动器和控制台初始化失败时，窗口可能尚未启用 ANSI。
    prompt = bilingual("bootstrap.pause.press_any_key") + ". . ."
    if colored:
        prompt = yellow(prompt)
    print("\n" + prompt, flush=True)
    try:
        read_key()
    except KeyboardInterrupt:
        # 暂停期间 Ctrl+C 与其他按键效果相同。
        return
