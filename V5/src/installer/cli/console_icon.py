"""设置安装器独立控制台左上角的图标。"""

import ctypes
from ctypes import wintypes
from pathlib import Path

from shared.op_result import OpResult, err, ok

_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_SM_CXSMICON = 49
_SM_CYSMICON = 50
_WM_SETICON = 0x0080
_ICON_SMALL = 0
_SMTO_ABORTIFHUNG = 0x0002


def set_console_icon(path: Path) -> OpResult[None]:
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetConsoleWindow.restype = wintypes.HWND
    window = kernel.GetConsoleWindow()
    if not window:
        return ok()

    user = ctypes.WinDLL("user32", use_last_error=True)
    # Python 进程看到的可能是 96 DPI，按控制台窗口的实际 DPI 选择 ICO 图层。
    get_dpi = getattr(user, "GetDpiForWindow", None)
    dpi = get_dpi(wintypes.HWND(window)) if get_dpi else 0
    if dpi:
        width = user.GetSystemMetricsForDpi(_SM_CXSMICON, dpi)
        height = user.GetSystemMetricsForDpi(_SM_CYSMICON, dpi)
    else:
        width = user.GetSystemMetrics(_SM_CXSMICON)
        height = user.GetSystemMetrics(_SM_CYSMICON)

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
        _ICON_SMALL,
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
