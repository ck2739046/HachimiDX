from PyQt6.QtCore import Qt
from PyQt6.QtGui import QWindow
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ..ui_style import UI_Style
from . import widget_utils
from .square_widget import SquareWidget


class MajdataPreviewPanel(QWidget):
    """上方嵌入 MajdataView，下方播放同步视频。"""

    def __init__(self, player: QMediaPlayer | None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(UI_Style.widget_spacing)

        self._view = SquareWidget()
        layout.addWidget(self._view)
        video_area = SquareWidget()
        layout.addWidget(video_area)
        video = QVideoWidget()
        video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        video_area.layout().addWidget(video)
        if player is not None:
            player.setVideoOutput(video)

    def resizeEvent(self, event) -> None:
        # 上下两个正方形平分扣除间距后的高度。
        width = (self.height() - self.layout().spacing()) // 2
        if width > 0 and self.width() != width:
            self.setFixedWidth(width)
        super().resizeEvent(event)

    def set_majdata_view_hwnd(self, hwnd: int) -> None:
        layout = self._view.layout()
        widget_utils.clear_layout(layout)
        window = QWindow.fromWinId(hwnd)
        layout.addWidget(QWidget.createWindowContainer(window, self))
