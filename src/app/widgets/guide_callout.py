from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygon
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..ui_style import UI_Style
from .button import create_outline_button


class _CalloutArrow(QWidget):
    """绘制带柄箭头及其阴影的透明覆盖层。"""

    def __init__(self, owner: GuideCallout):
        super().__init__(owner)
        self._owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, event):
        self._owner._paint_arrow(self)


class GuideCallout(QWidget):
    """指向目标控件的轻量引导气泡。

    由气泡和带柄箭头两个独立控件组成：
    - 气泡包含正文和 OK 按钮，宽度按文字自适应，超出上限后换行；
    - 箭头自动选择目标的上/下/左/右，并跟随父控件或目标几何变化；
    - 父控件 resize 或目标移动时重新定位，目标隐藏时关闭；
    - 不自动关闭，点 OK 或外部调用 close() 时关闭。
    """

    closed = pyqtSignal()

    BUBBLE_MIN_WIDTH = 200
    BUBBLE_MAX_WIDTH = 330
    MESSAGE_FONT_SIZE = 14
    PADDING = 12
    SHADOW_MARGIN = 12
    GAP = 36
    ARROW_LENGTH = 26
    ARROW_HEAD_LENGTH = 14
    ARROW_HEAD_HALF_WIDTH = 12
    ARROW_SHAFT_HALF_WIDTH = 4
    ARROW_BUBBLE_GAP = 8
    ARROW_ROUNDING = 4
    ARROW_OUTLINE = 1.0
    ARROW_SHADOW_MARGIN = 14
    EDGE_MARGIN = 8
    CORNER_INSET = 20

    def __init__(self, parent: QWidget):
        super().__init__(parent)

        self.setObjectName("guideCallout")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()

        self._target: QWidget | None = None
        self._tracked_parent: QWidget | None = None
        self._tracked_target: QWidget | None = None
        self._arrow_side = "left"
        self._arrow_tip = QPoint()
        self._closed_emitted = False

        self._bubble = QFrame(self)
        self._bubble.setObjectName("guideCalloutBubble")
        self._bubble.setStyleSheet(
            f"""
            QFrame#guideCalloutBubble {{
                background-color: {UI_Style.COLORS["accent"]};
                border: 1px solid {UI_Style.COLORS["accent_hover"]};
                border-radius: 6px;
            }}
            """
        )

        shadow = QGraphicsDropShadowEffect(self._bubble)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 100))
        shadow.setOffset(0, 3)
        self._bubble.setGraphicsEffect(shadow)

        bubble_layout = QVBoxLayout(self._bubble)
        bubble_layout.setContentsMargins(
            self.PADDING, self.PADDING, self.PADDING, self.PADDING
        )
        bubble_layout.setSpacing(8)

        self._message = QLabel(self._bubble)
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        self._message.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        message_font = QFont(self._message.font())
        message_font.setPixelSize(self.MESSAGE_FONT_SIZE)
        self._message.setFont(message_font)
        self._message.setStyleSheet("background: transparent; color: #FFFFFF;")
        bubble_layout.addWidget(self._message)

        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.addStretch(1)
        self._ok_button = create_outline_button("OK")
        self._ok_button.setMinimumWidth(64)
        self._ok_button.setStyleSheet(
            """
            QPushButton {
                background-color: transparent;
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.8);
                border-radius: 6px;
                padding: 0px 10px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.14);
            }
            QPushButton:pressed {
                background-color: rgba(255, 255, 255, 0.22);
            }
            """
        )
        self._ok_button.clicked.connect(self._on_ok_clicked)
        button_row.addWidget(self._ok_button)
        bubble_layout.addLayout(button_row)

        # 气泡和箭头分别绘制，各自带阴影。
        self._arrow_overlay = _CalloutArrow(self)
        arrow_shadow = QGraphicsDropShadowEffect(self._arrow_overlay)
        arrow_shadow.setBlurRadius(14)
        arrow_shadow.setColor(QColor(0, 0, 0, 160))
        arrow_shadow.setOffset(0, 2)
        self._arrow_overlay.setGraphicsEffect(arrow_shadow)
        self._arrow_overlay.raise_()

    # ------------------------------------------------------------------ API

    def show_for(
        self,
        target: QWidget,
        *,
        message: str,
        ok_text: str = "OK",
    ) -> bool:
        """设置目标与文案并显示；目标不可见时返回 False。"""
        self._detach_tracking()
        self._target = target
        self._closed_emitted = False

        # 气泡宽度按文字自然宽度计算，超过上限后换行。
        lines = message.splitlines() or [""]
        metrics = QFontMetrics(self._message.font())
        natural_width = max(metrics.horizontalAdvance(line.rstrip()) for line in lines)
        bubble_w = max(
            self.BUBBLE_MIN_WIDTH,
            min(
                self.BUBBLE_MAX_WIDTH,
                natural_width + 2 * self.PADDING + 2,
            ),
        )
        text_w = max(1, bubble_w - 2 * self.PADDING - 2)

        self._message.setMinimumHeight(0)
        self._message.setMaximumHeight(16777215)
        self._message.setText(message)
        self._message.setFixedWidth(text_w)
        self._message.adjustSize()
        needed_height = self._message.heightForWidth(text_w)
        if needed_height <= 0:
            needed_height = self._message.sizeHint().height()
        self._message.setFixedHeight(needed_height)

        self._ok_button.setText(ok_text)
        self._bubble.setFixedWidth(bubble_w)
        self._bubble.layout().activate()
        self._bubble.setFixedSize(
            bubble_w,
            self._bubble.layout().sizeHint().height(),
        )

        if not self._position():
            self.hide()
            return False

        self._attach_tracking()
        self.show()
        self.raise_()
        self._position()
        return True

    def reposition(self) -> None:
        """父控件/目标控件变化后重新定位。"""
        if self.isVisible():
            self._position()

    @property
    def arrow_side(self) -> str:
        """当前箭头方向：left / top / bottom / right。"""
        return self._arrow_side

    @property
    def bubble_geometry(self) -> QRect:
        """气泡在自身坐标系中的矩形（测试/调试用）。"""
        return self._bubble.geometry()

    @property
    def visual_geometry(self) -> QRect:
        """气泡 + 箭头在父控件坐标系中的矩形（不含阴影留白）。"""
        m = self.SHADOW_MARGIN
        return self.geometry().adjusted(m, m, -m, -m)

    # -------------------------------------------------------------- lifecycle

    def closeEvent(self, event):
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()
        self._detach_tracking()
        self._target = None
        super().closeEvent(event)

    def _on_ok_clicked(self) -> None:
        self.close()

    # --------------------------------------------------------------- tracking

    def _attach_tracking(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            parent.installEventFilter(self)
            self._tracked_parent = parent
        if self._target is not None:
            self._target.installEventFilter(self)
            self._tracked_target = self._target

    def _detach_tracking(self) -> None:
        if self._tracked_parent is not None:
            try:
                self._tracked_parent.removeEventFilter(self)
            except RuntimeError:
                pass
            self._tracked_parent = None
        if self._tracked_target is not None:
            try:
                self._tracked_target.removeEventFilter(self)
            except RuntimeError:
                pass
            self._tracked_target = None

    def eventFilter(self, obj, event):
        if not self.isVisible():
            return False

        event_type = event.type()
        if obj is self._tracked_target and event_type == QEvent.Type.Hide:
            self.close()
            return False

        if event_type in (
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.Show,
        ):
            if obj is self._tracked_parent or obj is self._tracked_target:
                self._position()
        return False

    # --------------------------------------------------------------- geometry

    def _position(self) -> bool:
        target = self._target
        parent = self.parentWidget()
        if target is None or parent is None:
            return False

        try:
            if not target.isVisibleTo(parent):
                return False
            target_rect = QRect(target.mapTo(parent, QPoint(0, 0)), target.size())
        except (AttributeError, RuntimeError):
            return False

        if not target_rect.isValid() or target_rect.isEmpty():
            return False

        bubble_w = self._bubble.width()
        bubble_h = self._bubble.height()
        if bubble_w <= 0 or bubble_h <= 0:
            return False

        # 在气泡 + 箭头的可视区域外留出阴影边距。
        margin = self.EDGE_MARGIN + self.SHADOW_MARGIN
        avail = parent.rect().adjusted(margin, margin, -margin, -margin)
        if avail.isEmpty():
            return False

        candidates = self._make_candidates(target_rect, bubble_w, bubble_h)
        chosen = None

        # 按方向优先级选择：主方向放得下即可，另一个轴夹紧到父控件内。
        for candidate in candidates:
            side, raw_x, raw_y, w, h = candidate
            if not self._primary_axis_fits(side, raw_x, raw_y, w, h, avail):
                continue

            x = self._clamp(
                raw_x, avail.left(), max(avail.left(), avail.right() - w + 1)
            )
            y = self._clamp(
                raw_y, avail.top(), max(avail.top(), avail.bottom() - h + 1)
            )
            candidate_rect = QRect(x, y, w, h)
            if candidate_rect.intersects(target_rect):
                continue

            chosen = (side, x, y, w, h)
            break

        if chosen is None:
            # 没有主方向放得下的位置：选可见面积最大的方向，再夹进父控件。
            chosen = max(
                candidates,
                key=lambda candidate: self._visible_area(
                    self._candidate_rect(candidate), avail
                ),
            )

        side, x, y, w, h = chosen
        x = min(max(x, avail.left()), max(avail.left(), avail.right() - w + 1))
        y = min(max(y, avail.top()), max(avail.top(), avail.bottom() - h + 1))

        # x/y 是可视区域（气泡 + 箭头）的位置；控件自身再向外扩阴影边距。
        m = self.SHADOW_MARGIN
        self.setGeometry(x - m, y - m, w + 2 * m, h + 2 * m)
        self._arrow_side = side
        self._layout_bubble(side, bubble_w, bubble_h, target_rect, x, y)
        self.update()
        return True

    def _make_candidates(
        self, target_rect: QRect, bubble_w: int, bubble_h: int
    ) -> list[tuple[str, int, int, int, int]]:
        arrow = self.ARROW_LENGTH
        gap = self.GAP

        # 每个 tuple：箭头方向、可视区域（气泡 + 箭头，不含阴影）的 x/y/w/h。
        # left  = 气泡在目标右侧，箭头在气泡左边朝左
        # top   = 气泡在目标下方，箭头在气泡上边朝上
        # bottom= 气泡在目标上方，箭头在气泡下边朝下
        # right = 气泡在目标左侧，箭头在气泡右边朝右
        arrow_span = arrow + self.ARROW_BUBBLE_GAP
        visual_w = bubble_w + arrow_span
        visual_h = bubble_h + arrow_span
        center_x = target_rect.center().x()
        center_y = target_rect.center().y()

        return [
            (
                "left",
                target_rect.right() + 1 + gap,
                center_y - bubble_h // 2,
                visual_w,
                bubble_h,
            ),
            (
                "top",
                center_x - bubble_w // 2,
                target_rect.bottom() + 1 + gap,
                bubble_w,
                visual_h,
            ),
            (
                "bottom",
                center_x - bubble_w // 2,
                target_rect.top() - gap - visual_h,
                bubble_w,
                visual_h,
            ),
            (
                "right",
                target_rect.left() - gap - visual_w,
                center_y - bubble_h // 2,
                visual_w,
                bubble_h,
            ),
        ]

    @staticmethod
    def _candidate_rect(candidate: tuple[str, int, int, int, int]) -> QRect:
        _, x, y, w, h = candidate
        return QRect(x, y, w, h)

    @staticmethod
    def _primary_axis_fits(
        side: str, x: int, y: int, w: int, h: int, avail: QRect
    ) -> bool:
        """只检查主方向：left/right 看横向，top/bottom 看纵向。"""
        if side in ("left", "right"):
            return x >= avail.left() and x + w <= avail.right() + 1
        return y >= avail.top() and y + h <= avail.bottom() + 1

    @staticmethod
    def _visible_area(rect: QRect, avail: QRect) -> int:
        inter = rect.intersected(avail)
        return max(0, inter.width()) * max(0, inter.height())

    def _layout_bubble(
        self,
        side: str,
        bubble_w: int,
        bubble_h: int,
        target_rect: QRect,
        x: int,
        y: int,
    ) -> None:
        """按可视区域（x/y 为父控件坐标）摆放气泡与箭头。"""
        m = self.SHADOW_MARGIN
        arrow = self.ARROW_LENGTH
        gap = self.ARROW_BUBBLE_GAP

        if side == "left":
            self._bubble.setGeometry(m + arrow + gap, m, bubble_w, bubble_h)
            tip_y = self._clamp(
                m + target_rect.center().y() - y,
                m + self.CORNER_INSET,
                m + bubble_h - self.CORNER_INSET,
            )
            self._arrow_tip = QPoint(m, tip_y)
        elif side == "top":
            self._bubble.setGeometry(m, m + arrow + gap, bubble_w, bubble_h)
            tip_x = self._clamp(
                m + target_rect.center().x() - x,
                m + self.CORNER_INSET,
                m + bubble_w - self.CORNER_INSET,
            )
            self._arrow_tip = QPoint(tip_x, m)
        elif side == "bottom":
            self._bubble.setGeometry(m, m, bubble_w, bubble_h)
            tip_x = self._clamp(
                m + target_rect.center().x() - x,
                m + self.CORNER_INSET,
                m + bubble_w - self.CORNER_INSET,
            )
            self._arrow_tip = QPoint(tip_x, m + bubble_h + gap + arrow)
        else:  # right
            self._bubble.setGeometry(m, m, bubble_w, bubble_h)
            tip_y = self._clamp(
                m + target_rect.center().y() - y,
                m + self.CORNER_INSET,
                m + bubble_h - self.CORNER_INSET,
            )
            self._arrow_tip = QPoint(m + bubble_w + gap + arrow, tip_y)

        # 箭头控件只覆盖箭头区域，并额外留出阴影边距。
        margin = self.ARROW_SHADOW_MARGIN
        head_half = self.ARROW_HEAD_HALF_WIDTH
        arrow = self.ARROW_LENGTH
        tip = self._arrow_tip
        if side == "left":
            arrow_rect = QRect(
                tip.x() - margin,
                tip.y() - head_half - margin,
                arrow + 2 * margin,
                2 * head_half + 2 * margin,
            )
        elif side == "top":
            arrow_rect = QRect(
                tip.x() - head_half - margin,
                tip.y() - margin,
                2 * head_half + 2 * margin,
                arrow + 2 * margin,
            )
        elif side == "bottom":
            arrow_rect = QRect(
                tip.x() - head_half - margin,
                self._bubble.geometry().bottom() + gap - margin,
                2 * head_half + 2 * margin,
                arrow + 2 * margin,
            )
        else:  # right
            arrow_rect = QRect(
                self._bubble.geometry().right() + gap - margin,
                tip.y() - head_half - margin,
                arrow + 2 * margin,
                2 * head_half + 2 * margin,
            )

        self._arrow_overlay.setGeometry(arrow_rect)
        self._arrow_overlay.raise_()
        self._arrow_overlay.update()

    @staticmethod
    def _clamp(value: int, low: int, high: int) -> int:
        return max(low, min(value, high))

    # ---------------------------------------------------------------- painting

    def _paint_arrow(self, widget: QWidget) -> None:
        """在覆盖层上绘制带柄箭头。"""
        painter = QPainter(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 绘制时换回 GuideCallout 的坐标系。
        painter.translate(-widget.x(), -widget.y())

        color = QColor(UI_Style.COLORS["accent"])
        if not color.isValid():
            color = QColor(Qt.GlobalColor.black)

        tip = self._arrow_tip
        bubble = self._bubble.geometry()
        head_len = self.ARROW_HEAD_LENGTH
        head_half = self.ARROW_HEAD_HALF_WIDTH
        shaft_half = self.ARROW_SHAFT_HALF_WIDTH
        gap = self.ARROW_BUBBLE_GAP

        if self._arrow_side == "left":
            base_x = tip.x() + head_len
            shaft_end_x = bubble.left() - gap
            points = [
                tip,
                QPoint(base_x, tip.y() - head_half),
                QPoint(base_x, tip.y() - shaft_half),
                QPoint(shaft_end_x, tip.y() - shaft_half),
                QPoint(shaft_end_x, tip.y() + shaft_half),
                QPoint(base_x, tip.y() + shaft_half),
                QPoint(base_x, tip.y() + head_half),
            ]
        elif self._arrow_side == "top":
            base_y = tip.y() + head_len
            shaft_end_y = bubble.top() - gap
            points = [
                tip,
                QPoint(tip.x() - head_half, base_y),
                QPoint(tip.x() - shaft_half, base_y),
                QPoint(tip.x() - shaft_half, shaft_end_y),
                QPoint(tip.x() + shaft_half, shaft_end_y),
                QPoint(tip.x() + shaft_half, base_y),
                QPoint(tip.x() + head_half, base_y),
            ]
        elif self._arrow_side == "bottom":
            base_y = tip.y() - head_len
            shaft_end_y = bubble.bottom() + gap
            points = [
                tip,
                QPoint(tip.x() + head_half, base_y),
                QPoint(tip.x() + shaft_half, base_y),
                QPoint(tip.x() + shaft_half, shaft_end_y),
                QPoint(tip.x() - shaft_half, shaft_end_y),
                QPoint(tip.x() - shaft_half, base_y),
                QPoint(tip.x() - head_half, base_y),
            ]
        else:  # right
            base_x = tip.x() - head_len
            shaft_end_x = bubble.right() + gap
            points = [
                tip,
                QPoint(base_x, tip.y() + head_half),
                QPoint(base_x, tip.y() + shaft_half),
                QPoint(shaft_end_x, tip.y() + shaft_half),
                QPoint(shaft_end_x, tip.y() - shaft_half),
                QPoint(base_x, tip.y() - shaft_half),
                QPoint(base_x, tip.y() - head_half),
            ]

        polygon = QPolygon(points)
        outline = self.ARROW_OUTLINE
        rounding = self.ARROW_ROUNDING

        # 先画白色外圈，再画 accent 填充；圆角连接和圆头笔触让边缘圆润。
        white_pen = QPen(QColor(255, 255, 255, 235), rounding + 2 * outline)
        white_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        white_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(white_pen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawPolygon(polygon)

        accent_pen = QPen(color, rounding)
        accent_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        accent_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(accent_pen)
        painter.setBrush(color)
        painter.drawPolygon(polygon)
