"""从项目 ICO 加载安装窗口的图标。"""

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

from shared.op_result import OpResult, err, ok

_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_SM_CXICON = 11
_SM_CYICON = 12
_SM_CXSMICON = 49
_SM_CYSMICON = 50
_WM_SETICON = 0x0080
_ICON_SMALL = 0
_ICON_BIG = 1
_SMTO_ABORTIFHUNG = 0x0002


_TITLE = "HachimiDX Installer"


def _terminal_window(user: ctypes.WinDLL, pid: int, title: str) -> int | None:
    window = None
    buffer = ctypes.create_unicode_buffer(256)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def find(hwnd, _) -> bool:
        nonlocal window
        handle = wintypes.HWND(hwnd)
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        # 提升权限时标题可能带本地化的管理员前缀。
        if (
            owner.value == pid
            and user.IsWindowVisible(handle)
            and user.GetWindowTextW(handle, buffer, len(buffer))
            and buffer.value.endswith(title)
        ):
            window = hwnd
            return False  # EnumWindows 收到 False 后停止枚举。
        return True

    user.EnumWindows(find, 0)
    return window


def _find_own_window(user: ctypes.WinDLL, pid: int) -> int | None:
    # 同一 WT 进程可以有多个窗口。只设置会响应本次控制台标题变化的那个。
    title = f"{_TITLE} [{os.getpid()}]"
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.SetConsoleTitleW(title):
        return None
    try:
        # 终端异步更新标题，SetConsoleTitleW 返回时窗口标题可能仍是旧值。
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            window = _terminal_window(user, pid, title)
            if window:
                return window
            time.sleep(0.03)
        return None
    finally:
        kernel.SetConsoleTitleW(_TITLE)


def set_console_icon(path: Path, *, terminal_pid: int) -> OpResult[int]:
    user = ctypes.WinDLL("user32", use_last_error=True)
    window = _find_own_window(user, terminal_pid)
    if not window:
        return err(
            "Cannot find installer window",
            code="bootstrap.icon.set_failed",
            error_raw=(path, terminal_pid),
        )

    # Python 进程看到的可能是 96 DPI，按控制台窗口的实际 DPI 选择 ICO 图层。
    get_dpi = getattr(user, "GetDpiForWindow", None)
    dpi = get_dpi(wintypes.HWND(window)) if get_dpi else 0

    def metric(index: int) -> int:
        if dpi:
            return user.GetSystemMetricsForDpi(index, dpi)
        return user.GetSystemMetrics(index)

    large = _set_icon(
        user, window, path, _ICON_BIG, metric(_SM_CXICON), metric(_SM_CYICON)
    )
    if not large.is_ok:
        return large
    small = _set_icon(
        user, window, path, _ICON_SMALL, metric(_SM_CXSMICON), metric(_SM_CYSMICON)
    )
    if not small.is_ok:
        return small
    return ok(window)


def _set_icon(
    user, window: int, path: Path, kind: int, width: int, height: int
) -> OpResult[None]:
    user.LoadImageW.restype = wintypes.HICON
    icon = user.LoadImageW(
        None, str(path), _IMAGE_ICON, width, height, _LR_LOADFROMFILE
    )
    if not icon:
        return err(
            "Cannot load installer icon",
            code="bootstrap.icon.load_failed",
            error_raw=(path, ctypes.WinError(ctypes.get_last_error())),
        )

    # 控制台由另一个进程托管，避免窗口无响应时卡住安装。图标由安装器进程持有到退出。
    user.SendMessageTimeoutW.restype = wintypes.LPARAM
    sent = user.SendMessageTimeoutW(
        wintypes.HWND(window),
        _WM_SETICON,
        kind,
        wintypes.HICON(icon),
        _SMTO_ABORTIFHUNG,
        500,
        None,
    )
    if not sent:
        return err(
            "Cannot set installer icon",
            code="bootstrap.icon.set_failed",
            error_raw=(path, ctypes.WinError(ctypes.get_last_error())),
        )
    return ok()
