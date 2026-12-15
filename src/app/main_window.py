"""Main Window - 主窗口框架"""

from __future__ import annotations

from pathlib import Path

import i18n
from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon, QWindow
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from PyQt6ElaWidgetTools import ElaIconType, ElaThemeType, eTheme

from src.core.schemas.op_result import OpResult, err, ok
from src.core.schemas.settings_config import (
    MAIN_APP_H_MAX,
    MAIN_APP_H_MIN,
    MAIN_APP_W_MAX,
    MAIN_APP_W_MIN,
)
from src.core.schemas.settings_config import SettingsConfig_Definitions as S_Defs
from src.services import (
    AllServices,
    AppInfoManage,
    MajdataSession,
    PathManage,
    SettingsManage,
    VideoSyncServer,
    check_update,
)

from .pages.about_dialog import show_about_dialog
from .pages.majdata_page import MajdataPage
from .pages.settings_page import SettingsPage
from .pages.tasks_page import TasksPage
from .pages.tools_subpages.arcade_timing import ArcadeTimingPage
from .pages.tools_subpages.measure_bpm import MeasureBpmPage
from .pages.tools_subpages.merge_charts import MergeChartsPage
from .pages.tools_subpages.run_ffmpeg import RunFFmpegPage
from .pages.tools_subpages.simply_align import SimplyAlignPage
from .ui_style import UI_Style
from .widgets import GuideCallout, SquareWidget, widget_utils
from .widgets.main_navigation import MainNavigation

# Lite 版跳过导入 auto_rechart_page
if not AppInfoManage.is_lite():
    from .pages.auto_rechart_page import AutoRechartPage


class _CallbackEmitter(QObject):
    """Execute callables in Qt main thread via signal."""

    callback_signal = pyqtSignal(object)

    def __init__(self):
        super().__init__()

    def emit_callback(self, callback) -> None:
        self.callback_signal.emit(callback)


class MajdataPreviewPanel(QWidget):
    """MajdataX 页面内的 MajdataView 和视频预览。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(UI_Style.widget_spacing)

        # 上方：MajdataView
        self.majdataview_placeholder = SquareWidget()
        layout.addWidget(self.majdataview_placeholder)

        # 下方：VideoPlayer
        self.video_placeholder = SquareWidget()
        layout.addWidget(self.video_placeholder)

    def resizeEvent(self, event):
        """
        根据高度动态调整宽度，以保持内部两个子控件为正方形。
        高度是 qt 自动计算，所以仅调整宽度。
        计算公式：
        Height = 2 * Width + Spacing
        Width = (Height - Spacing) / 2
        """

        # 计算目标宽度
        spacing = UI_Style.widget_spacing
        target_width = (self.height() - spacing) // 2
        # 设置宽度
        if target_width > 0 and self.width() != target_width:
            self.setFixedWidth(target_width)

        super().resizeEvent(event)

    def set_majdata_view_hwnd(self, hwnd: int) -> None:

        layout = self.majdataview_placeholder.layout()
        # 清理旧容器，避免 restart 后重复嵌入
        widget_utils.clear_layout(layout)
        win = QWindow.fromWinId(int(hwnd))
        container = QWidget.createWindowContainer(win, self)  # parent = self
        layout.addWidget(container)

    def set_video_widget(self, widget: QWidget) -> None:

        layout = self.video_placeholder.layout()
        layout.addWidget(widget)


class MainWindow(QMainWindow):
    """主窗口由左侧主导航和右侧页面区组成。"""

    def __init__(self):
        super().__init__()
        self._majdata_session = None
        self._closing: bool = False
        self._about_nav_key: str = ""

        # 安装器 receipt 的一次性模型设置提醒
        self._pending_model_setup_notice = False
        self._model_notice_shown = False
        self._install_callout: GuideCallout | None = None

        scale_result = SettingsManage.get(S_Defs.main_app_ui_scale.key)
        self._runtime_ui_scale = (
            int(scale_result.value)
            if scale_result.is_ok
            else S_Defs.main_app_ui_scale.default
        )

        # Video player
        self._media_player = QMediaPlayer(self)

        # Cross-thread callback executor (for sync server)
        self._callback_emitter = _CallbackEmitter()
        self._callback_emitter.callback_signal.connect(self._execute_callback)

        self.setup_ui()
        self._prepare_model_setup_notice()

    def setup_ui(self):
        """设置主窗口"""

        # 设置窗口标题和图标
        self.setWindowTitle("HachimiDX")
        self.setWindowIcon(QIcon(str(PathManage.APP_ICON_PATH)))

        # 设置窗口硬性边界
        self.setMinimumSize(MAIN_APP_W_MIN, MAIN_APP_H_MIN)
        self.setMaximumSize(MAIN_APP_W_MAX, MAIN_APP_H_MAX)

        # 获取窗口默认尺寸配置
        result_w = SettingsManage.get(S_Defs.main_app_w_default.key)
        result_h = SettingsManage.get(S_Defs.main_app_h_default.key)
        if not result_w.is_ok or not result_h.is_ok:
            print(
                "--Warning: MainWindow.setup_ui: "
                + i18n.t(
                    "general.error_SettingsManage_get_failed",
                    keyy=f"{S_Defs.main_app_w_default.key} / {S_Defs.main_app_h_default.key}",
                )
            )
        else:
            self.resize(result_w.value, result_h.value)

        # 设置背景色
        self.setStyleSheet(f"background-color: {UI_Style.COLORS['bg']};")

        # 创建中心 widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 主导航贴左，页边距由内容区保留。
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self._setup_pages(main_layout)

        # Init Video player
        self._init_video_player()

        # 恢复上次窗口尺寸/位置
        self._restore_window_state()

        # 启动 MajdataSession
        self._majdata_session = MajdataSession(self)
        self._majdata_session.ready.connect(self._on_majdata_ready)
        # 结果刻意不处理，但保留变量：下面注释掉的检查要用它
        result = self._majdata_session.start()  # noqa: F841
        # if not result.is_ok:
        #     print(f"--Warning: MajdataSession.start failed: {result.error_msg}")

        # Majdata 页面的 restart maj 请求
        self.majdata_page.restart_requested.connect(self._majdata_session.restart)

        # 检查更新 (延迟1s)
        QTimer.singleShot(1000, check_update)

    def _setup_pages(self, main_layout: QHBoxLayout) -> None:
        eTheme.setThemeMode(ElaThemeType.ThemeMode.Dark)
        self.nav_bar = MainNavigation()
        main_layout.addWidget(self.nav_bar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        spacing = UI_Style.widget_spacing
        content_layout.setContentsMargins(spacing, spacing, spacing, spacing)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        main_layout.addWidget(content, 1)

        majdata_workspace = QWidget()
        majdata_layout = QHBoxLayout(majdata_workspace)
        majdata_layout.setContentsMargins(0, 0, 0, 0)
        majdata_layout.setSpacing(spacing)
        self.majdata_preview = MajdataPreviewPanel()
        self.majdata_page = MajdataPage(media_player=self._media_player)
        majdata_layout.addWidget(self.majdata_preview)
        majdata_layout.addWidget(self.majdata_page, 1)

        icons = ElaIconType.IconName
        self._pages_by_key: dict[str, QWidget] = {}
        self._add_navigation_page(
            i18n.t("app.nav_bar.majdata_label"),
            majdata_workspace,
            PathManage.MAJDATAX_ICON_PATH,
            svg_size=24,
        )
        self.auto_rechart_page = None
        if not AppInfoManage.is_lite():
            self.auto_rechart_page = AutoRechartPage()
            self._add_navigation_page(
                i18n.t("app.nav_bar.auto_rechart_label"),
                self.auto_rechart_page,
                icons.WandMagicSparkles,
            )
        self._add_navigation_page(
            i18n.t("app.nav_bar.tasks_label"), TasksPage(), icons.ListCheck
        )

        self.nav_bar.add_separator()

        arcade_timing_page = ArcadeTimingPage()
        self.simply_align_page = SimplyAlignPage()
        measure_bpm_page = MeasureBpmPage()
        tool_pages = (
            ("arcade_timing", arcade_timing_page, icons.Stopwatch),
            ("simply_align", self.simply_align_page, icons.Waveform),
            ("run_ffmpeg", RunFFmpegPage(), icons.Film),
            ("measure_bpm", measure_bpm_page, icons.Music),
            ("merge_charts", MergeChartsPage(), icons.CodeMerge),
        )
        for name, page, icon in tool_pages:
            self._add_navigation_page(i18n.t(f"app.sub_nav_bar.{name}_label"), page, icon)
        arcade_timing_page.request_simply_align.connect(self._on_request_simply_align)
        if self.auto_rechart_page is not None:
            measure_bpm_page.request_send_to_auto_rechart.connect(
                self._on_send_to_auto_rechart
            )

        # 关于按钮在底栏设置上方：只弹窗，不切换页面。
        self._about_nav_key = self.nav_bar.add_footer_action(
            i18n.t("app.about.window_title"), icons.CircleExclamation
        )
        self.settings_page = SettingsPage()
        self._add_navigation_page(
            i18n.t("app.nav_bar.settings_label"), self.settings_page, icons.Gear, footer=True
        )
        self.nav_bar.navigationNodeClicked.connect(self._on_navigation)
        self.nav_bar.navigation(majdata_workspace.property("ElaPageKey"), False)

    def _add_navigation_page(
        self,
        title: str,
        page: QWidget,
        icon: ElaIconType.IconName | Path,
        *,
        footer: bool = False,
        svg_size: int | None = None,
    ) -> None:
        self.nav_bar.add_page(title, page, icon, footer=footer, svg_size=svg_size)
        self._pages_by_key[page.property("ElaPageKey")] = page
        self.stack.addWidget(page)

    def _on_navigation(self, _node_type, key: str, _is_route_back: bool) -> None:
        if self._about_nav_key and key == self._about_nav_key:
            show_about_dialog(self)
            return
        page = self._pages_by_key.get(key)
        if page is not None:
            self.stack.setCurrentWidget(page)

    def _on_request_simply_align(self, reference_path: str, target_path: str) -> None:
        self.simply_align_page.set_files_and_auto_run(reference_path, target_path)
        self.nav_bar.navigation(self.simply_align_page.property("ElaPageKey"), False)

    def _on_send_to_auto_rechart(self, bpm_config_path: str) -> None:
        if self.auto_rechart_page.set_measure_bpm_result(bpm_config_path):
            self.nav_bar.navigation(self.auto_rechart_page.property("ElaPageKey"), False)

    def _prepare_model_setup_notice(self) -> None:
        """取走本次 receipt 的模型设置提醒，并在首次显示前切到设置页。"""
        self._pending_model_setup_notice = (
            AllServices.take_pending_model_setup_notice()
        )
        if not self._pending_model_setup_notice or AppInfoManage.is_lite():
            self._pending_model_setup_notice = False
            return
        self.nav_bar.navigation(self.settings_page.property("ElaPageKey"), False)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending_model_setup_notice and not self._model_notice_shown:
            self._model_notice_shown = True
            # 等设置页完成布局后再取检查按钮坐标
            QTimer.singleShot(50, self._show_model_setup_notice)

    def _show_model_setup_notice(self) -> None:
        if not self._pending_model_setup_notice:
            return
        self._pending_model_setup_notice = False

        target = self.settings_page.check_model_button
        content_area = self.stack
        if target is None or not target.isVisibleTo(content_area):
            print("--Warning: model setup notice target is not visible.")
            return

        callout = GuideCallout(content_area)
        self._install_callout = callout
        callout.closed.connect(self._on_model_setup_callout_closed)
        self.stack.currentChanged.connect(self._dismiss_model_setup_callout)
        target.clicked.connect(self._dismiss_model_setup_callout)

        shown = callout.show_for(
            target,
            message=i18n.t("app.install_notice.message"),
            ok_text=i18n.t("app.install_notice.ui_ok"),
        )
        if not shown:
            print("--Warning: failed to show model setup notice.")
            callout.deleteLater()
            self._install_callout = None
        else:
            callout.raise_()

    def _dismiss_model_setup_callout(self, *_args) -> None:
        if self._install_callout is not None:
            self._install_callout.close()

    def _on_model_setup_callout_closed(self) -> None:
        self._install_callout = None

    def _restore_window_state(self) -> None:
        restore_maximized = False
        # 是否启用了 "记住窗口状态" 功能
        res = SettingsManage.get(S_Defs.main_app_remember_window_state.key)
        if res.is_ok and res.value is True:
            # 已启用，获取上次保存的窗口状态
            result = SettingsManage.get(S_Defs.main_app_window_state.key)
            state = result.value if result.is_ok else None
            if state is not None and state.ui_scale == self._runtime_ui_scale:
                # 成功获取到上次窗口状态，尝试恢复
                restore_maximized = bool(getattr(state, "maximized", False))
                center = QPoint(state.x + state.width // 2, state.y + state.height // 2)
                if any(
                    screen.availableGeometry().contains(center)
                    for screen in QApplication.screens()
                ):
                    self.setGeometry(state.x, state.y, state.width, state.height)
                    if restore_maximized:
                        self.setWindowState(
                            self.windowState() | Qt.WindowState.WindowMaximized
                        )
                    return
        # fallback: 居中显示
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        self.move(
            available.x() + (available.width() - self.width()) // 2,
            available.y() + (available.height() - self.height()) // 2,
        )
        if restore_maximized:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _save_window_state(self) -> None:
        # 是否启用了 "记住窗口状态" 功能
        res = SettingsManage.get(S_Defs.main_app_remember_window_state.key)
        if not res.is_ok or not res.value:
            return
        # 已启用，保存当前窗口状态
        geometry = self.normalGeometry()
        save_result = SettingsManage.set(
            S_Defs.main_app_window_state.key,
            {
                "x": geometry.x(),
                "y": geometry.y(),
                "width": geometry.width(),
                "height": geometry.height(),
                "ui_scale": self._runtime_ui_scale,
                "maximized": self.isMaximized(),
            },
        )
        if not save_result.is_ok:
            print(
                f"--Warning: Failed to save main window state: {save_result.error_msg}"
            )

    def reset_window_to_default(self) -> OpResult:
        """重置窗口尺寸为默认值并居中显示，不修改已记忆的窗口状态。"""
        w = SettingsManage.get(S_Defs.main_app_w_default.key)
        h = SettingsManage.get(S_Defs.main_app_h_default.key)
        if not w.is_ok or not h.is_ok:
            return err(
                f"Failed to load default window size: {w.error_msg} / {h.error_msg}"
            )

        self.resize(w.value, h.value)

        screen = QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.move(
                available.x() + (available.width() - self.width()) // 2,
                available.y() + (available.height() - self.height()) // 2,
            )

        return ok()

    def _init_video_player(self) -> None:

        video_widget = QVideoWidget()
        video_widget.setAspectRatioMode(
            Qt.AspectRatioMode.KeepAspectRatioByExpanding
        )

        self._media_player.setVideoOutput(video_widget)
        self.majdata_preview.set_video_widget(video_widget)

        # Bind global sync server to this window's media player and UI-thread executor
        try:
            server = VideoSyncServer.get_instance()
            server.set_media_player(self._media_player)
            server.set_main_thread_callback(self.execute_in_main_thread)
        except Exception as e:
            print(f"--Warning: Failed to bind Majdata sync server: {e}")

    def execute_in_main_thread(self, callback) -> None:
        """Schedule a callable to run in Qt main thread."""
        try:
            self._callback_emitter.emit_callback(callback)
        except Exception:
            pass

    @pyqtSlot(object)
    def _execute_callback(self, callback) -> None:
        try:
            callback()
        except Exception as e:
            print(f"[MajdataSync] Error executing callback: {e}")

    def closeEvent(self, event):
        # Non-blocking shutdown

        if self._closing:
            event.accept()
            return

        self._closing = True

        # 保存本次窗口尺寸/位置
        self._save_window_state()

        # Reset video player
        self._media_player.stop()
        self._media_player.setSource(QUrl())

        try:
            # 开始退出 majdata，后通过信号得知退出完成
            self._majdata_session.shutdown_finished.connect(
                lambda: QApplication.instance().quit()
            )
            self._majdata_session.shutdown()
        except Exception:
            QApplication.instance().quit()

        event.ignore()  # 此处忽略，不退出，等待 majdata 信号

    def _on_majdata_ready(self, view_hwnd: int, edit_hwnd: int) -> None:
        try:
            self.majdata_preview.set_majdata_view_hwnd(int(view_hwnd))
        except Exception as e:
            print(f"--Warning: Failed to embed MajdataView: {e}")

        try:
            self.majdata_page.set_edit_hwnd(int(edit_hwnd))
        except Exception as e:
            print(f"--Warning: Failed to embed MajdataEdit: {e}")
