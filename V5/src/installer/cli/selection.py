"""Windows 终端中的单选菜单。最后一项固定为退出。"""

import msvcrt
import os
import sys
import time
import unicodedata

from .color import RESET, green, reverse
from .pause import read_key

# getwch() 返回的扩展键有两种前缀。H/K 对应上/左，P/M 对应下/右。
_PREVIOUS_KEYS = ("\xe0H", "\x00H", "\xe0K", "\x00K")
_NEXT_KEYS = ("\xe0P", "\x00P", "\xe0M", "\x00M")


def format_option_lines(label: str, selected: bool, *, preview: bool) -> list[str]:
    """预览和确认使用相同的缩进，只有预览中的当前标题需要反显。"""
    title, *details = label.splitlines()
    if not selected:
        heading = f"    {title}"
    elif preview:
        heading = " > " + reverse(f" {title} ") + " <"
    else:
        heading = f"  > {title} <"
    lines = [heading]
    if details:
        lines.extend("      " + detail for detail in details)
        lines.append("")
    return lines


def _wrap_menu_line(text: str, width: int) -> list[str]:
    """显式折行以便计算光标回退行数。保留颜色和反显控制序列。"""
    rows = []
    row_start = 0
    used_columns = 0
    in_color_sequence = False
    for index, char in enumerate(text):
        # ANSI 颜色和反显序列保留在文本里，但不占用终端列宽。
        if char == "\x1b":
            in_color_sequence = True
        if in_color_sequence:
            in_color_sequence = char != "m"
            continue

        # 中文宽字符和全角字符占两列。与终端配置一致，歧义宽度按一列计算。
        char_width = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if used_columns and used_columns + char_width > width:
            rows.append(text[row_start:index])
            row_start = index
            used_columns = 0
        used_columns += char_width
    rows.append(text[row_start:])
    return rows


def _draw_menu(
    labels: list[str],
    selected: int,
    size: os.terminal_size,
    hint: str,
    recommendation: str,
) -> None:
    # 留出最后一列，避免终端在手动折行之外再自动换行。
    rows = []
    selected_row = 0
    width = max(1, size.columns - 1)
    for index, label in enumerate(labels):
        is_selected = index == selected
        if is_selected:
            # 设备详情可能跨多行，选项索引不能直接当作屏幕行号。
            selected_row = len(rows)
        lines = format_option_lines(label, is_selected, preview=True)
        if recommendation and index == 0:
            gap = " " if is_selected else "  "
            lines[0] += gap + green(recommendation)
        for line in lines:
            rows.extend(_wrap_menu_line(line, width))
    rows.append("")
    rows.extend(_wrap_menu_line(hint, width))

    # 放不下全部选项时，优先让选中标题可见。接近末尾时向上补足一屏。
    height = max(1, size.lines - 1)
    last_page_start = max(0, len(rows) - height)
    first_row = min(selected_row, last_page_start)
    visible_rows = rows[first_row : first_row + height]

    # 每次清除旧预览，画完后把光标移回选项区左上角，方便下一次重绘。
    rows_to_move_up = len(visible_rows) - 1
    move_up = f"\x1b[{rows_to_move_up}A" if rows_to_move_up else ""
    preview = "\n".join(visible_rows)
    print(f"\r\x1b[J{preview}{RESET}\r{move_up}", end="", flush=True)


def select_option(
    labels: list[str],
    default: int,
    *,
    hint: str,
    recommendation: str = "",
) -> int:
    """只处理临时画面和读键。返回确认的索引，包括最后的退出项。"""
    selected = default
    interactive = sys.stdout.isatty()
    if interactive:
        # 丢弃上一阶段积压的按键，尤其是连续按下的回车。
        while msvcrt.kbhit():
            read_key()
    try:
        if interactive:
            print("\x1b[?25l", end="", flush=True)
        last_drawn = None
        while True:
            if interactive:
                size = os.get_terminal_size()
                # 等待按键时也检查窗口尺寸，只有尺寸或选中项变化时才重绘。
                if last_drawn != (size, selected):
                    _draw_menu(labels, selected, size, hint, recommendation)
                    last_drawn = (size, selected)
                if not msvcrt.kbhit():
                    time.sleep(0.03)
                    continue
            key = read_key()
            if key == "\r":
                return selected

            # 取模让首尾循环。数字、字母及其他无关按键直接忽略。
            if key in _PREVIOUS_KEYS:
                selected = (selected - 1) % len(labels)
            elif key in _NEXT_KEYS:
                selected = (selected + 1) % len(labels)
    finally:
        if interactive:
            # 确认和中断都要清掉预览并恢复光标，正式菜单由 Console 输出。
            print("\r\x1b[J\x1b[?25h", end="", flush=True)
