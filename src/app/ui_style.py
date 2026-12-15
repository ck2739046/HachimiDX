"""
UI Style Configuration
提供统一的ui风格
"""

from typing import ClassVar


class UI_Style:
    # 配色方案
    COLORS: ClassVar[dict[str, str]] = {
        "bg": "#303030",
        "nav_bg": "#222833",
        "nav_selected": "#2463CC",
        "text_primary": "#E8E8E8",
        "text_secondary": "#8D99AE",
        "light_grey": "#707070",
        "grey": "#454545",
        "grey_hover": "#505050",
        "surface": "#17203D",
        "surface_hover": "#212C47",
        "accent": "#2770E4",
        "accent_hover": "#3A86FF",
        "stop": "#B61D2D",
        "stop_hover": "#DC3545",
        # Semantic status text colors (readable on the page background)
        "success": "#5FC97E",
        "warning": "#E6B450",
        "error": "#FF8A8A",
        # Task status colors (Tasks page)
        "task_pending": "#005F66",  # cyan
        "task_running": "#1F6F3D",  # green
        "task_ended": "#3D3D3D",  # gray
    }

    widget_spacing = 10
    element_height = 25
    default_text_size = 13
    row_spacing = 12

    output_log_widget_height = 320
    main_navbar_height = 50
    sub_navbar_height = 35
