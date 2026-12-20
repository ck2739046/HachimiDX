"""Windows 控制台输入模式。只在等待用户操作时允许鼠标选取文本。"""

import ctypes
import sys
from collections.abc import Iterator
from contextlib import contextmanager

_STD_INPUT_HANDLE = -10
_ENABLE_PROCESSED_INPUT = 0x0001
_ENABLE_MOUSE_INPUT = 0x0010
_ENABLE_QUICK_EDIT_MODE = 0x0040
_ENABLE_EXTENDED_FLAGS = 0x0080
_KEY_EVENT = 0x0001
_MODIFIER_KEYS = (0x10, 0x11, 0x12)  # Shift、Ctrl、Alt


class _KeyEvent(ctypes.Structure):
    _fields_ = [
        ("key_down", ctypes.c_int32),
        ("repeat_count", ctypes.c_uint16),
        ("virtual_key", ctypes.c_uint16),
        ("scan_code", ctypes.c_uint16),
        ("character", ctypes.c_uint16),
        ("control_state", ctypes.c_uint32),
    ]


class _InputRecord(ctypes.Structure):
    # INPUT_RECORD 的事件联合体中键盘事件最大。其他类型读出后直接跳过。
    _fields_ = [("event_type", ctypes.c_uint16), ("key", _KeyEvent)]


def _input_mode() -> tuple[ctypes.WinDLL, int, int] | None:
    if sys.platform != "win32" or sys.stdin is None or not sys.stdin.isatty():
        return None

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.restype = ctypes.c_void_p
    kernel.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

    handle = kernel.GetStdHandle(_STD_INPUT_HANDLE)
    mode = ctypes.c_uint32()
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
        return None
    return kernel, handle, mode.value


def prepare_input() -> None:
    """选中文本会暂停控制台输出，安装期间禁用快速编辑。"""
    current = _input_mode()
    if current is None:
        return

    kernel, handle, mode = current
    # 禁用鼠标事件转发，让控制台自己处理滚轮。
    mode |= _ENABLE_EXTENDED_FLAGS
    mode &= ~(_ENABLE_QUICK_EDIT_MODE | _ENABLE_MOUSE_INPUT)
    kernel.SetConsoleMode(handle, mode)


@contextmanager
def quick_edit(
    *, single_key: bool = False
) -> Iterator[tuple[ctypes.WinDLL, int] | None]:
    """临时允许复制。输入结束、Ctrl+C 或 EOF 都要恢复等待前的模式。"""
    current = _input_mode()
    if current is None:
        yield None
        return

    kernel, handle, mode = current
    # Windows 要求设置或清除快速编辑位时同时指定 EXTENDED_FLAGS。
    waiting = mode | _ENABLE_EXTENDED_FLAGS | _ENABLE_QUICK_EDIT_MODE
    if single_key:
        # 暂停时将 Ctrl+C 作为普通按键读取，避免触发进程中断。
        waiting &= ~_ENABLE_PROCESSED_INPUT
    if not kernel.SetConsoleMode(handle, waiting):
        yield None
        return

    try:
        yield kernel, handle
    finally:
        kernel.SetConsoleMode(handle, mode | _ENABLE_EXTENDED_FLAGS)


def _read_key(kernel: ctypes.WinDLL, handle: int) -> bool:
    """忽略窗口、松键和单独的修饰键事件，避免复制时按下 Ctrl 就退出。"""
    record = _InputRecord()
    count = ctypes.c_uint32()
    while kernel.ReadConsoleInputW(
        ctypes.c_void_p(handle), ctypes.byref(record), 1, ctypes.byref(count)
    ):
        if record.event_type != _KEY_EVENT or not record.key.key_down:
            continue
        if record.key.virtual_key not in _MODIFIER_KEYS:
            return True
    return False


def wait_for_key() -> None:
    """getwch 在等待时会清空控制台模式。直接读按键事件才能保留快速编辑。"""
    with quick_edit(single_key=True) as console:
        if console is not None and _read_key(*console):
            return

    # 终端不支持输入模式切换或读取事件时，仍能按原有方式退出。
    import msvcrt

    msvcrt.getwch()
