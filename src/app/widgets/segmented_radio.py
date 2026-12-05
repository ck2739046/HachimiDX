"""SegmentedRadioGroup：方角分段单选控件。

行为与视觉：

- N 个选项（N >= 2，不设上限）在同一个大框里，等宽排列；
- 选中项由一块会滑动的蓝色纯色底板表示；
- 大框/高亮都使用 UI_Style 纯色 token，文字统一 text_primary；
- 只允许点击 / 键盘方向键切换，不支持拖动；
- 高亮切换动画 80–260ms（OutCubic），快速改选从当前位置反向；
- 接受一次切换后 80ms 内的点击忽略。

选项既可以是字符串，也可以是 SegmentOption（文字 / 图标 / 图标+文字）。
tooltip 可以在选项上给，也可以通过构造参数的 tooltips 列表按索引覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PyQt6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ..ui_style import UI_Style
from .widget_utils import set_pointer_cursor

# ---- 几何 ----------------------------------------------------------------
FRAME_BORDER = 1
FRAME_PADDING = 2
FRAME_RADIUS = 6
HIGHLIGHT_RADIUS = 4
H_TEXT_PADDING = 14
DRAW_PADDING = 6
ICON_TEXT_GAP = 6
TEXT_SIZE = UI_Style.default_text_size
MIN_FRAME_HEIGHT = 22

# 大框内边距之和（1px 描边 + 2px padding），以及从控件外缘到内容区的总内缩
FRAME_INSET = FRAME_BORDER + FRAME_PADDING
CONTENT_INSET = FRAME_INSET

# ---- 动效与冷却 ----------------------------------------------------------
ANIM_BASE_MS = 110
ANIM_MIN_MS = 80
ANIM_MAX_MS = 260
COOLDOWN_MS = 80
TOOLTIP_TIMER_MS = 450

# ---- 颜色 ----------------------------------------------------------------
# 全部取 UI_Style token；控件背景/高亮不再使用渐变。
_FRAME_BG = QColor(UI_Style.COLORS["grey"])
_FRAME_BORDER = QColor(UI_Style.COLORS["grey_hover"])
_HIGHLIGHT = QColor(UI_Style.COLORS["accent"])
_HIGHLIGHT_HOVER = QColor(UI_Style.COLORS["accent_hover"])
_HIGHLIGHT_BORDER = QColor(UI_Style.COLORS["accent_hover"])
_HOVER_BG = QColor(UI_Style.COLORS["grey_hover"])
_DISABLED_FRAME_BG = QColor(UI_Style.COLORS["bg"])
_DISABLED_FRAME_BORDER = QColor(UI_Style.COLORS["grey"])
_DISABLED_HIGHLIGHT = QColor(UI_Style.COLORS["grey"])
_DISABLED_HIGHLIGHT_BORDER = QColor(UI_Style.COLORS["light_grey"])
_TEXT_PRIMARY = QColor(UI_Style.COLORS["text_primary"])


@dataclass(frozen=True)
class SegmentOption:
    """一个分段的展示与取值。"""

    label: str = ""
    value: str | None = None
    icon: QIcon | None = None
    tooltip: str | None = None


class SegmentedRadioGroup(QWidget):
    """N 选一的方角分段控件（N >= 2），自绘。"""

    currentChanged = pyqtSignal(int)
    currentValueChanged = pyqtSignal(str)

    def __init__(
        self,
        options: Sequence[str | SegmentOption],
        tooltips: Sequence[str | None] | None = None,
        *,
        height: int = UI_Style.element_height,
        min_segment_width: int = 60,
        expand: bool = False,
        icon_size: int = 18,
        parent=None,
    ):
        super().__init__(parent)

        if height < MIN_FRAME_HEIGHT:
            raise ValueError(f"height must be >= {MIN_FRAME_HEIGHT}")
        if min_segment_width < 20:
            raise ValueError("min_segment_width must be >= 20")
        if icon_size < 8:
            raise ValueError("icon_size must be >= 8")

        self._height = int(height)
        self._min_segment_width = int(min_segment_width)
        self._expand = bool(expand)
        self._icon_size = int(icon_size)

        self._options = self._normalize_options(options, tooltips)
        self._option_count = len(self._options)

        self._selected_index = 0
        self._position = 0.0
        self._hover_index = -1
        self._pressed_index = -1
        self._cooldown = QElapsedTimer()
        self._tooltip_timer = QTimer(self)
        self._tooltip_timer.setSingleShot(True)
        self._tooltip_timer.setInterval(TOOLTIP_TIMER_MS)
        self._pending_tooltip_index = -1
        self._tooltip_timer.timeout.connect(self._show_tooltip)

        font = QFont(self.font())
        font.setPixelSize(TEXT_SIZE)
        self.setFont(font)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        set_pointer_cursor(self)

        self._compute_geometry()
        self._refresh_segment_width()

        self._anim = QPropertyAnimation(self, b"highlightPosition", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    # ---- 选项整理 --------------------------------------------------------
    @staticmethod
    def _normalize_options(
        options: Sequence[str | SegmentOption],
        tooltips: Sequence[str | None] | None,
    ) -> tuple[SegmentOption, ...]:
        if isinstance(tooltips, str):
            raise TypeError("tooltips must be a sequence, not a single string")

        raw_options = list(options)
        if len(raw_options) < 2:
            raise ValueError("SegmentedRadioGroup requires at least 2 options")

        raw_tooltips = [] if tooltips is None else list(tooltips)
        if len(raw_tooltips) > len(raw_options):
            raise ValueError("tooltips length must not exceed options length")

        resolved: list[SegmentOption] = []
        for index, raw in enumerate(raw_options):
            if isinstance(raw, str):
                option = SegmentOption(label=raw, value=raw)
            elif isinstance(raw, SegmentOption):
                option = raw
            else:
                raise TypeError(
                    "options must contain only str or SegmentOption, "
                    f"got {type(raw).__name__}"
                )

            tooltip = option.tooltip
            if index < len(raw_tooltips) and raw_tooltips[index]:
                tooltip = str(raw_tooltips[index])

            icon = option.icon
            if icon is not None and not isinstance(icon, QIcon):
                raise TypeError("SegmentOption.icon must be QIcon")

            value = option.value if option.value is not None else option.label
            resolved.append(
                SegmentOption(
                    label=option.label,
                    value=str(value),
                    icon=icon,
                    tooltip=tooltip,
                )
            )

        return tuple(resolved)

    # ---- 尺寸 ------------------------------------------------------------
    def _content_width(self, option: SegmentOption, fm: QFontMetrics) -> float:
        text_width = float(fm.horizontalAdvance(option.label)) if option.label else 0.0
        icon_width = float(self._icon_size) if self._has_icon(option) else 0.0
        gap = float(ICON_TEXT_GAP) if text_width > 0 and icon_width > 0 else 0.0
        return icon_width + gap + text_width

    @staticmethod
    def _has_icon(option: SegmentOption) -> bool:
        return option.icon is not None and not option.icon.isNull()

    def _compute_geometry(self) -> None:
        fm = QFontMetrics(self.font())
        max_content = max(self._content_width(opt, fm) for opt in self._options)
        self._base_segment_width = max(
            float(self._min_segment_width), max_content + 2 * H_TEXT_PADDING
        )
        frame_width = (
            self._option_count * self._base_segment_width + 2 * FRAME_INSET
        )
        self._base_widget_width = int(round(frame_width))
        self._widget_height = self._height

        self.setFixedHeight(self._widget_height)
        if self._expand:
            self.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            self.setMinimumWidth(self._base_widget_width)
            self.resize(self._base_widget_width, self._widget_height)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self.setFixedWidth(self._base_widget_width)

        self.updateGeometry()

    def sizeHint(self) -> QSize:
        return QSize(self._base_widget_width, self._widget_height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _refresh_segment_width(self) -> None:
        content_width = self.width() - 2 * CONTENT_INSET
        self._segment_width = max(
            float(self._min_segment_width),
            content_width / self._option_count,
        )

    def resizeEvent(self, event) -> None:
        self._refresh_segment_width()
        super().resizeEvent(event)
        self.update()

    # ---- 公开状态 --------------------------------------------------------
    def currentIndex(self) -> int:
        return self._selected_index

    def currentValue(self) -> str:
        return self._options[self._selected_index].value or ""

    def segmentCount(self) -> int:
        return self._option_count

    def setCurrentIndex(self, index: int, animate: bool = True) -> None:
        if not 0 <= index < self._option_count:
            raise IndexError(f"index out of range: {index}")
        self._apply_selection(index, animate=bool(animate), user=False)

    def setCurrentValue(self, value: str, animate: bool = True) -> bool:
        for index, option in enumerate(self._options):
            if option.value == value:
                self._apply_selection(index, animate=bool(animate), user=False)
                return True
        return False

    # ---- 动画属性 --------------------------------------------------------
    def _get_highlight_position(self) -> float:
        return self._position

    def _set_highlight_position(self, value: float) -> None:
        value = max(0.0, min(float(self._option_count - 1), float(value)))
        if value == self._position:
            return
        self._position = value
        self.update()

    highlightPosition = pyqtProperty(
        float, _get_highlight_position, _set_highlight_position
    )

    def _apply_selection(self, index: int, *, animate: bool, user: bool) -> bool:
        if index == self._selected_index:
            return False
        if user:
            if not self.isEnabled():
                return False
            if (
                self._cooldown.isValid()
                and self._cooldown.elapsed() < COOLDOWN_MS
            ):
                return False
            self._cooldown.restart()

        self._selected_index = index
        self.currentChanged.emit(index)
        self.currentValueChanged.emit(self.currentValue())

        if not animate:
            self._anim.stop()
            self._set_highlight_position(float(index))
            return True

        start = self._position
        distance = abs(float(index) - start) * self._segment_width
        duration = int(
            max(
                ANIM_MIN_MS,
                min(ANIM_MAX_MS, round(ANIM_BASE_MS + distance)),
            )
        )
        self._anim.stop()
        self._anim.setStartValue(start)
        self._anim.setEndValue(float(index))
        self._anim.setDuration(duration)
        self._anim.start()
        return True

    # ---- 命中 / 交互 -----------------------------------------------------
    def _frame_rect(self) -> QRectF:
        return QRectF(0, 0, self.width(), self.height())

    def _content_rect(self) -> QRectF:
        return self._frame_rect().adjusted(
            FRAME_INSET, FRAME_INSET, -FRAME_INSET, -FRAME_INSET
        )

    def _segment_at(self, position: QPoint | QPointF) -> int:
        frame = self._frame_rect()
        if not frame.contains(QPointF(position)):
            return -1
        content = self._content_rect()
        x = float(position.x())
        if x < content.left() or x >= content.right():
            return -1
        index = int((x - content.left()) / self._segment_width)
        return max(0, min(self._option_count - 1, index))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._pressed_index = self._segment_at(event.position())
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.isEnabled():
            index = self._segment_at(event.position())
            self._update_hover(index)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            released_at = self._segment_at(event.position())
            pressed = self._pressed_index
            self._pressed_index = -1
            if self.isEnabled() and pressed >= 0 and released_at == pressed:
                self._apply_selection(pressed, animate=True, user=True)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _update_hover(self, index: int) -> None:
        if index == self._hover_index:
            return
        self._hover_index = index
        self._update_tooltip(index)
        self.update()

    def enterEvent(self, event) -> None:
        self._update_hover(self._segment_at(self.mapFromGlobal(QCursor.pos())))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._pressed_index = -1
        self._update_hover(-1)
        super().leaveEvent(event)

    def _update_tooltip(self, index: int) -> None:
        self._tooltip_timer.stop()
        self._pending_tooltip_index = index
        if not self.isEnabled() or index < 0:
            QToolTip.hideText()
            return
        if self._tooltip_text(index):
            self._tooltip_timer.start()
        else:
            QToolTip.hideText()

    def _tooltip_text(self, index: int) -> str | None:
        if not 0 <= index < self._option_count:
            return None
        option = self._options[index]
        if option.tooltip:
            return option.tooltip
        if self._is_label_elided(index):
            return option.label
        return None

    def _is_label_elided(self, index: int) -> bool:
        option = self._options[index]
        if not option.label:
            return False
        fm = QFontMetrics(self.font())
        available = self._label_available_width(option)
        return fm.horizontalAdvance(option.label) > available

    def _label_available_width(self, option: SegmentOption) -> float:
        available = self._segment_width - 2 * DRAW_PADDING
        if self._has_icon(option):
            available -= self._icon_size
            if option.label:
                available -= ICON_TEXT_GAP
        return max(0.0, available)

    def _show_tooltip(self) -> None:
        index = self._pending_tooltip_index
        if (
            index < 0
            or index != self._hover_index
            or not self.isEnabled()
        ):
            return
        text = self._tooltip_text(index)
        if not text:
            return
        content = self._content_rect()
        x = content.left() + (index + 0.5) * self._segment_width
        global_pos = self.mapToGlobal(QPoint(int(x), self.height()))
        QToolTip.showText(global_pos, text, self)

    # ---- 键盘 / 焦点 -----------------------------------------------------
    def keyPressEvent(self, event) -> None:
        if not self.isEnabled():
            super().keyPressEvent(event)
            return
        target = self._selected_index
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            target = max(0, target - 1)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            target = min(self._option_count - 1, target + 1)
        elif key == Qt.Key.Key_Home:
            target = 0
        elif key == Qt.Key.Key_End:
            target = self._option_count - 1
        else:
            super().keyPressEvent(event)
            return
        event.accept()
        self._apply_selection(target, animate=True, user=True)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            set_pointer_cursor(self)
            if not self.isEnabled():
                self._pressed_index = -1
                self._update_hover(-1)
            self.update()

    # ---- 绘制 ------------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        frame = self._frame_rect()
        content = self._content_rect()
        enabled = self.isEnabled()

        self._draw_frame(painter, frame, enabled)
        self._draw_hover_background(painter, content, enabled)
        self._draw_highlight(painter, content, enabled)
        self._draw_labels(painter, content, enabled)

        painter.end()

    def _draw_rounded_panel(
        self,
        painter: QPainter,
        rect: QRectF,
        radius: float,
        fill: QColor | None = None,
        border: QColor | None = None,
    ) -> None:
        """用同一套圆角路径画框 / 高亮 / 悬停底。"""
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if fill is not None:
            painter.fillPath(path, QBrush(fill))
        if border is not None:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(border, 1))
            painter.drawPath(path)

    def _draw_frame(self, painter: QPainter, frame: QRectF, enabled: bool) -> None:
        self._draw_rounded_panel(
            painter,
            QRectF(
                frame.left() + 0.5,
                frame.top() + 0.5,
                frame.width() - 1,
                frame.height() - 1,
            ),
            FRAME_RADIUS,
            _FRAME_BG if enabled else _DISABLED_FRAME_BG,
            _FRAME_BORDER if enabled else _DISABLED_FRAME_BORDER,
        )

    def _draw_hover_background(
        self, painter: QPainter, content: QRectF, enabled: bool
    ) -> None:
        index = self._hover_index
        if not enabled or index < 0 or index == self._selected_index:
            return
        left = content.left() + index * self._segment_width
        self._draw_rounded_panel(
            painter,
            QRectF(
                left + 1,
                content.top() + 1,
                self._segment_width - 2,
                content.height() - 2,
            ),
            3,
            _HOVER_BG,
        )

    def _draw_highlight(
        self, painter: QPainter, content: QRectF, enabled: bool
    ) -> None:
        left = content.left() + self._position * self._segment_width
        if enabled and self._hover_index == self._selected_index:
            fill = _HIGHLIGHT_HOVER
            border = _HIGHLIGHT_BORDER
        elif enabled:
            fill = _HIGHLIGHT
            border = _HIGHLIGHT_BORDER
        else:
            fill = _DISABLED_HIGHLIGHT
            border = _DISABLED_HIGHLIGHT_BORDER

        self._draw_rounded_panel(
            painter,
            QRectF(
                left + 0.5,
                content.top() + 0.5,
                self._segment_width - 1,
                content.height() - 1,
            ),
            HIGHLIGHT_RADIUS,
            fill,
            border,
        )

    def _draw_labels(
        self, painter: QPainter, content: QRectF, enabled: bool
    ) -> None:
        fm = QFontMetrics(self.font())
        painter.setFont(self.font())
        center_y = content.center().y()
        baseline = center_y + (fm.ascent() - fm.descent()) / 2

        for index, option in enumerate(self._options):
            color = _TEXT_PRIMARY

            segment_left = content.left() + index * self._segment_width
            center_x = segment_left + self._segment_width / 2

            text = option.label
            available = self._label_available_width(option)
            if text and fm.horizontalAdvance(text) > available:
                text = fm.elidedText(
                    text,
                    Qt.TextElideMode.ElideRight,
                    max(0, int(available)),
                )
            text_width = float(fm.horizontalAdvance(text)) if text else 0.0
            icon_width = float(self._icon_size) if self._has_icon(option) else 0.0
            gap = (
                float(ICON_TEXT_GAP)
                if text_width > 0 and icon_width > 0
                else 0.0
            )
            group_width = icon_width + gap + text_width
            start_x = center_x - group_width / 2

            if icon_width > 0:
                icon_rect = QRect(
                    int(round(start_x)),
                    int(round(center_y - icon_width / 2)),
                    self._icon_size,
                    self._icon_size,
                )
                self._draw_icon(
                    painter, option, icon_rect, enabled
                )
                start_x += icon_width + gap

            if text:
                painter.setPen(color)
                painter.drawText(QPointF(start_x, baseline), text)

    def _draw_icon(
        self,
        painter: QPainter,
        option: SegmentOption,
        rect: QRect,
        enabled: bool,
    ) -> None:
        icon = option.icon
        if icon is None or icon.isNull():
            return

        mode = QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled
        icon.paint(
            painter,
            rect,
            Qt.AlignmentFlag.AlignCenter,
            mode,
        )


def create_segmented_radio_group(
    options: Sequence[str | SegmentOption],
    tooltips: Sequence[str | None] | None = None,
    *,
    height: int = UI_Style.element_height,
    min_segment_width: int = 60,
    expand: bool = False,
    icon_size: int = 18,
) -> SegmentedRadioGroup:
    """创建 N 选一的方角分段控件（N >= 2）。"""
    return SegmentedRadioGroup(
        options,
        tooltips,
        height=height,
        min_segment_width=min_segment_width,
        expand=expand,
        icon_size=icon_size,
    )
