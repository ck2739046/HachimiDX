from __future__ import annotations

import os
from functools import partial
from pathlib import Path

try:
    import win32gui
except ImportError:
    from win32 import win32gui

import i18n
from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QWindow
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from src.core.schemas.op_result import OpResult, err, ok
from src.core.tools import show_notify_dialog
from src.services import MajdataCommandClient

from ..ui_style import UI_Style
from ..widgets import (
    SquareWidget,
    create_check_box,
    create_combo_box,
    create_directory_selection_row,
    create_label,
    create_split_drop_button,
    widget_utils,
)

_MAJDATA_PAGE_INSTANCE: MajdataPage | None = None

# maidata 下拉：扫描目录时排除的程序生成结果文件
_MAIDATA_EXCLUDED_NAMES = frozenset(
    ("track_result.txt", "detect_result.txt", "note_preprocess_result.txt")
)
# 各下拉的初始优先文件（按顺序取第一个命中）；初始扫描与点击刷新共用
_MAIDATA_PREFERRED_NAMES = ("maidata.txt",)
_TRACK_PREFERRED_NAMES = ("track.mp3", "track.ogg", "sync.mp3", "sync.ogg")
_VIDEO_PREFERRED_NAMES = ("sync.mp4",)


def _collect_maidata_files(entries: list[str]) -> list[str]:
    return sorted(
        name
        for name in entries
        if name.lower().endswith(".txt") and name.lower() not in _MAIDATA_EXCLUDED_NAMES
    )


def _collect_track_files(entries: list[str]) -> list[str]:
    return sorted(name for name in entries if name.lower().endswith((".mp3", ".ogg")))


def _collect_video_files(entries: list[str]) -> list[str]:
    return sorted(name for name in entries if name.lower().endswith(".mp4"))


def _choose_combo_index(
    items: list[str],
    current_text: str,
    preferred_names: tuple[str, ...],
    *,
    keep_current: bool,
) -> int:
    """返回下拉应选中的索引（-1 表示未选中）。

    优先级：保留当前选中（仅刷新时）→ 优先文件 → 第一个 → 未选中。
    """
    if not items:
        return -1
    if keep_current and current_text and current_text in items:
        return items.index(current_text)
    for name in preferred_names:
        if name in items:
            return items.index(name)
    return 0


_REFRESH_SPECS = {
    "maidata": (_collect_maidata_files, _MAIDATA_PREFERRED_NAMES),
    "track": (_collect_track_files, _TRACK_PREFERRED_NAMES),
    "video": (_collect_video_files, _VIDEO_PREFERRED_NAMES),
}


class MajdataPreviewPanel(QWidget):
    """上方嵌入 MajdataView，下方播放同步视频。"""

    def __init__(self, player: QMediaPlayer | None, parent: QWidget) -> None:
        super().__init__(parent)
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

    def set_majdata_view_hwnd(self, hwnd: int) -> None:
        layout = self._view.layout()
        widget_utils.clear_layout(layout)
        window = QWindow.fromWinId(hwnd)
        layout.addWidget(QWidget.createWindowContainer(window, self))


class MajdataPage(QWidget):
    # 请求重启 Maj（关闭后重新启动），由 MainWindow 连接到 MajdataSession.restart
    restart_requested = pyqtSignal()

    def __init__(self, media_player=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        global _MAJDATA_PAGE_INSTANCE
        _MAJDATA_PAGE_INSTANCE = self

        self._media_player = media_player  # QMediaPlayer 实例，用于控制视频播放
        self._majdataedit_placeholder: QWidget | None = None

        self._select_song_button = None
        self._selected_song_path: Path | None = None
        self._maidata_combo = None
        self._track_combo = None
        self._video_combo = None
        self._play_video_checkbox = None

        # 存储 MajdataEdit 窗口句柄引用
        self._edit_hwnd: int | None = None

        # 目录失效提示是否已排队（防止同一瞬间连点叠窗）
        self._dir_notice_pending = False

        self._setup_ui()

    def _setup_ui(self) -> None:

        self.preview = MajdataPreviewPanel(self._media_player, self)
        self._editor = QWidget(self)
        layout = QVBoxLayout(self._editor)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top control bar
        top_control_bar = self._setup_control_bar()
        layout.addWidget(top_control_bar)

        # MajdataEdit Embed area
        self._majdataedit_placeholder = QWidget()
        self._majdataedit_placeholder.setStyleSheet(
            f"background-color: {UI_Style.COLORS['grey']};"
        )
        embed_layout = QVBoxLayout(self._majdataedit_placeholder)
        embed_layout.setContentsMargins(0, 0, 0, 0)
        embed_layout.setSpacing(0)
        layout.addWidget(self._majdataedit_placeholder, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # 同一轮定位两列，避免预览在自己的 resizeEvent 中改宽后编辑区滞后一帧。
        rect = self.contentsRect()
        gap = UI_Style.widget_spacing
        # 窄高窗口给编辑区至少保留一半宽度，同时保持两个预览为正方形。
        height = min(rect.height(), rect.width())
        width = max(0, (height - gap) // 2)
        self.preview.setGeometry(rect.x(), rect.y(), width, height)
        self._editor.setGeometry(rect.adjusted(width + gap, 0, 0, 0))

    def set_edit_hwnd(self, hwnd: int) -> None:
        """Embed MajdataEdit by hwnd."""

        # 清理旧的嵌入容器，避免 restart 后重复叠加
        widget_utils.clear_layout(self._majdataedit_placeholder.layout())

        self._edit_hwnd = hwnd
        win = QWindow.fromWinId(hwnd)
        container = QWidget.createWindowContainer(win, self)  # parent = self
        self._majdataedit_placeholder.layout().addWidget(container, 1)

    def _setup_control_bar(self) -> QWidget:

        bar = QWidget()
        bar.setFixedHeight(50)
        bar.setStyleSheet("background-color: #3A3A3A;")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)

        # Directory selection button (only button, no path display)
        self._select_song_button, _, _song_button_help = create_directory_selection_row(
            button_text=i18n.t("app.majdata_page.ui_select_song_button"),
            help_text=i18n.t("app.majdata_page.ui_song_help"),
            button_length=100,
            on_button_clicked_handler=self._on_song_directory_selected,
        )
        layout.addWidget(self._select_song_button)
        layout.addWidget(_song_button_help)
        # Maidata choose (stretch 14)
        self._maidata_combo = create_combo_box(show_tooltip=True)
        layout.addWidget(self._maidata_combo, 14)
        # Track choose (stretch 20)
        self._track_combo = create_combo_box(show_tooltip=True)
        layout.addWidget(self._track_combo, 20)
        # Video choose (stretch 20)
        self._video_combo = create_combo_box(show_tooltip=True)
        layout.addWidget(self._video_combo, 20)
        # 每次点开下拉前重读歌曲目录（可取消本次弹出，例如目录失效时）
        for kind, combo in (
            ("maidata", self._maidata_combo),
            ("track", self._track_combo),
            ("video", self._video_combo),
        ):
            combo.set_before_popup_handler(partial(self._before_combo_popup, kind))
        # Label + CheckBox: play video in MajdataView
        view_group = QWidget()
        view_group_layout = QHBoxLayout(view_group)
        view_group_layout.setContentsMargins(0, 0, 0, 0)
        view_group_layout.setSpacing(4)
        play_video_label = create_label(i18n.t("app.majdata_page.ui_view_label"))
        view_group_layout.addWidget(play_video_label)
        self._play_video_checkbox = create_check_box(True)
        view_group_layout.addWidget(self._play_video_checkbox)
        layout.addWidget(view_group)
        # Load button
        load_btn = create_split_drop_button(
            i18n.t("app.majdata_page.ui_load_button"),
            [
                i18n.t("app.majdata_page.ui_unload_video"),
                i18n.t("app.majdata_page.ui_restart_maj"),
            ],
            width=70,
            show_tooltip=True,
            item_tooltips=[
                i18n.t("app.majdata_page.ui_unload_video_tooltip"),
                i18n.t("app.majdata_page.ui_restart_maj_tooltip"),
            ],
        )
        layout.addWidget(load_btn)

        # connect
        load_btn.clicked.connect(self.on_load_clicked)
        load_btn.item_triggered.connect(self._on_load_menu_triggered)

        return bar

    def showEvent(self, event) -> None:
        """页面显示时启用 MajdataEdit 窗口输入."""
        super().showEvent(event)
        if self._edit_hwnd:
            win32gui.EnableWindow(self._edit_hwnd, True)

    def hideEvent(self, event) -> None:
        """页面隐藏时禁用 MajdataEdit 窗口输入，防止拦截其他页面的键盘输入."""
        super().hideEvent(event)
        if self._edit_hwnd:
            win32gui.EnableWindow(self._edit_hwnd, False)

    # ------------------------------------------------------------------
    # 歌曲目录扫描与下拉刷新
    # ------------------------------------------------------------------

    def _combo_for_kind(self, kind: str):
        if kind == "maidata":
            return self._maidata_combo
        if kind == "track":
            return self._track_combo
        return self._video_combo

    def _read_song_dir(self, path: Path) -> OpResult[list[str]]:
        """读取歌曲目录表层条目；失败返回 err（error_msg 可直接展示）。"""
        try:
            return ok(os.listdir(path))
        except OSError as exc:
            return err(
                error_msg=i18n.t(
                    "app.majdata_page.warning_read_song_dir_failed",
                    error=f"{path}：{exc}",
                ),
                error_raw=exc,
            )

    def _apply_combo_items(
        self,
        combo,
        items: list[str],
        *,
        keep_current: bool,
        preferred_names: tuple[str, ...] = (),
    ) -> None:
        """更新下拉选项并修正选中项；列表未变化时只修正索引。"""
        current_text = combo.currentText()
        existing_items = [combo.itemText(i) for i in range(combo.count())]
        target_index = _choose_combo_index(
            items,
            current_text,
            preferred_names,
            keep_current=keep_current,
        )

        if existing_items == items:
            if combo.currentIndex() != target_index:
                combo.setCurrentIndex(target_index)
            return

        combo.blockSignals(True)
        try:
            combo.clear()
            if items:
                combo.addItems(items)
            combo.setCurrentIndex(target_index)
        finally:
            combo.blockSignals(False)

    def _reset_song_selection(self) -> None:
        """歌曲目录已失效：清空三个下拉并回到“未选择歌曲”状态。"""
        self._selected_song_path = None
        for combo in (self._maidata_combo, self._track_combo, self._video_combo):
            self._apply_combo_items(combo, [], keep_current=False)

    def _schedule_dir_notice(self, message: str) -> None:
        """延后到本次事件处理结束后再弹模态提示，避免在弹出路径里跑嵌套事件循环。"""
        if self._dir_notice_pending:
            return
        self._dir_notice_pending = True

        def _show() -> None:
            self._dir_notice_pending = False
            show_notify_dialog(i18n.t("app.majdata_page.dialog_title"), message)

        QTimer.singleShot(0, _show)

    def _before_combo_popup(self, kind: str) -> bool:
        """下拉弹出前重读歌曲目录；返回 False 取消本次弹出。"""
        if self._selected_song_path is None:
            return True

        path = self._selected_song_path
        result = self._read_song_dir(path)
        if not result.is_ok:
            if not path.is_dir():
                # 目录被删除/挪走：三个下拉一起失效
                self._reset_song_selection()
                self._schedule_dir_notice(
                    i18n.t(
                        "app.majdata_page.warning_song_dir_missing",
                        path=str(path),
                    )
                )
            else:
                # 目录还在但本次读取失败：保留现状，允许下次点击重试
                self._schedule_dir_notice(result.error_msg)
            return False

        collector, preferred_names = _REFRESH_SPECS[kind]
        self._apply_combo_items(
            self._combo_for_kind(kind),
            collector(result.value or []),
            keep_current=True,
            preferred_names=preferred_names,
        )
        return True

    def _on_song_directory_selected(self, song_dir_path: str) -> None:
        """Scan and update maidata, track, video comboboxes when song directory is selected."""

        song_path = Path(song_dir_path)
        if not song_path.exists() or not song_path.is_dir():
            return

        try:
            entries = os.listdir(song_path)
        except OSError as exc:
            show_notify_dialog(
                i18n.t("app.majdata_page.dialog_title"),
                i18n.t("app.majdata_page.warning_read_song_dir_failed", error=str(exc)),
            )
            return

        # Update selected song path
        self._selected_song_path = song_path

        for kind, combo in (
            ("maidata", self._maidata_combo),
            ("track", self._track_combo),
            ("video", self._video_combo),
        ):
            collector, preferred_names = _REFRESH_SPECS[kind]
            self._apply_combo_items(
                combo,
                collector(entries),
                keep_current=False,
                preferred_names=preferred_names,
            )

    @pyqtSlot()
    def on_load_clicked(self) -> None:

        # Check if song directory is selected
        if self._selected_song_path is None:
            return

        selected_maidata = self._maidata_combo.currentText()
        selected_track = self._track_combo.currentText()
        selected_video = self._video_combo.currentText()
        is_play_video = self._play_video_checkbox.isChecked()

        if not selected_maidata or not selected_track:
            return

        majdataview_has_video = bool(selected_video and is_play_video)

        # Reset video player
        self.unload_video()

        # Send load command to MajdataEdit
        MajdataCommandClient.get_instance().send_load(
            str(self._selected_song_path),
            selected_maidata,
            selected_track,
            selected_video if majdataview_has_video else None,
        )

        # Load video to media player (if applicable)
        # 发送 load 指令后再加载视频到本地播放器
        if not selected_video:
            return

        video_path = self._selected_song_path / selected_video
        if self._media_player is not None:
            self._media_player.setSource(QUrl.fromLocalFile(str(video_path)))
            self._media_player.pause()

    @pyqtSlot(int, str)
    def _on_load_menu_triggered(self, row: int, text: str) -> None:
        if row == 0:
            # 只卸载本地播放器里的视频，不关闭 Majdata
            self.unload_video()
        elif row == 1:
            self.restart_requested.emit()

    def unload_video(self) -> None:
        if self._media_player is not None:
            self._media_player.stop()
            self._media_player.setSource(QUrl())

    @classmethod
    def try_unload_video_if_matches(cls, target_path: Path) -> None:
        """当传入路径与当前已加载视频相同，让播放器卸载视频"""

        try:
            majdata_page = _MAJDATA_PAGE_INSTANCE
            if majdata_page is None:
                return
            if majdata_page._media_player is None:
                return
            # 获取当前已加载的视频路径
            source = majdata_page._media_player.source()
            if source.isEmpty():
                return
            loaded_file = source.toLocalFile()
            if not loaded_file:
                return
            # 如果与传入的视频相同，则卸载视频
            norm_loaded = os.path.normpath(os.path.abspath(loaded_file)).lower()
            norm_target = os.path.normpath(os.path.abspath(str(target_path))).lower()
            if norm_loaded == norm_target:
                majdata_page.unload_video()
        except Exception:
            return
