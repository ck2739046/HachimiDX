"""圆形胶囊开关组件。"""

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    pyqtProperty,
)
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import QAbstractButton, QSizePolicy

from ..ui_style import UI_Style
from .widget_utils import set_pointer_cursor

TRACK_WIDTH = 36
TRACK_HEIGHT = 20
KNOB_INSET = 2
ANIMATION_MS = 140


class ToggleSwitch(QAbstractButton):
    """圆形胶囊开关：胶囊轨道 + 圆形滑块。"""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)

        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(TRACK_WIDTH, TRACK_HEIGHT)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        set_pointer_cursor(self)

        self._hover = False
        self._position = 1.0 if checked else 0.0

        self._anim = QPropertyAnimation(self, b"knobPosition", self)
        self._anim.setDuration(ANIMATION_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)

        self.setChecked(checked)

    def _get_knob_position(self) -> float:
        return self._position

    def _set_knob_position(self, value: float) -> None:
        self._position = max(0.0, min(1.0, float(value)))
        self.update()

    knobPosition = pyqtProperty(
        float, _get_knob_position, _set_knob_position
    )

    def _on_toggled(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        self._anim.stop()

        # 页面初始化时控件通常还不可见，直接落到最终状态，避免载入动画
        if not self.isVisible():
            self._set_knob_position(target)
            return

        self._anim.setStartValue(self._position)
        self._anim.setEndValue(target)
        self._anim.start()

    def sizeHint(self) -> QSize:
        return QSize(TRACK_WIDTH, TRACK_HEIGHT)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            set_pointer_cursor(self)
            if not self.isEnabled():
                self._hover = False
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        colors = UI_Style.COLORS
        enabled = self.isEnabled()

        if not enabled:
            track_color = QColor(colors["grey"])
            knob_color = QColor(colors["light_grey"])
        elif self.isChecked():
            track_color = QColor(
                colors["accent_hover"] if self._hover else colors["accent"]
            )
            knob_color = QColor(colors["text_primary"])
        else:
            track_color = QColor(
                colors["grey_hover"] if self._hover else colors["grey"]
            )
            knob_color = QColor(colors["text_primary"])

        track = QRectF(0, 0, self.width(), self.height())
        radius = track.height() / 2
        path = QPainterPath()
        path.addRoundedRect(track, radius, radius)
        painter.fillPath(path, track_color)

        knob_diameter = track.height() - KNOB_INSET * 2
        travel = track.width() - knob_diameter - KNOB_INSET * 2
        knob_x = KNOB_INSET + travel * self._position
        knob_y = (track.height() - knob_diameter) / 2
        painter.setBrush(knob_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(
            QRectF(knob_x, knob_y, knob_diameter, knob_diameter)
        )

        painter.end()


def create_toggle_switch(default_checked: bool = False) -> ToggleSwitch:
    """创建圆形胶囊开关。"""
    return ToggleSwitch(checked=default_checked)
