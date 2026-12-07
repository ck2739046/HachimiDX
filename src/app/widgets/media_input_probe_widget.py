import i18n
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from src.core.schemas.media_config import MediaType
from src.core.schemas.op_result import print_op_result
from src.core.tools import FFprobeInspect, FFprobeInspectResult

from ..ui_style import UI_Style
from .file_selection_row import create_file_selection_row
from .help_icon import create_help_icon
from .label import create_label

I18N_Prefix = "app.widgets.media_input_probe_widget"

_ROW_SPACING = 5


class MediaInputProbeWidget(QWidget):
    # Signal
    # 如果成功，结果是空字符串
    # 如果失败，结果是错误信息
    media_loaded = pyqtSignal(str)

    def __init__(
        self,
        parent=None,
        select_file_button_help: str | None = None,
        select_file_button_text: str | None = None,
        select_file_button_length: int | None = None,
        select_file_filter: str | None = None,
        show_file_info: bool = True,
    ):

        super().__init__(parent)

        # widgets
        self.input_file_path_display_line_edit = None
        self.probe_result_row = None
        self.probe_result_display_label = None

        # data
        self.selected_file_duration = None
        self.selected_file_type = MediaType.UNKNOWN
        self.selected_video_fps = None
        # 最近一次探测失败的详细 OpResult（给页面写日志用，不放进弹窗）
        self.last_error_detail = ""

        self._init_ui(
            select_file_button_help,
            select_file_button_text,
            select_file_button_length,
            select_file_filter,
            show_file_info=show_file_info,
        )

    def _init_ui(
        self,
        select_file_button_help: str,
        select_file_button_text: str,
        select_file_button_length: int,
        select_file_filter: str | None = None,
        show_file_info: bool = True,
    ):

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(UI_Style.row_spacing)

        # Row 1: File selection
        (
            select_file_button,
            self.input_file_path_display_line_edit,
            select_file_help,
        ) = create_file_selection_row(
            button_text=select_file_button_text
            or i18n.t(f"{I18N_Prefix}.ui_select_input_file_button"),
            button_length=select_file_button_length,
            help_text=select_file_button_help,
            on_button_clicked_handler=self._on_input_file_selected,
            name_filter=select_file_filter,
        )

        row1_layout = QHBoxLayout()
        row1_layout.setSpacing(_ROW_SPACING)
        row1_layout.setContentsMargins(0, 0, 0, 0)
        # select_file_help 在未提供 help 文本时为 None，需跳过
        for widget in (
            select_file_button,
            select_file_help,
            self.input_file_path_display_line_edit,
        ):
            if widget is not None:
                row1_layout.addWidget(widget)
        layout.addLayout(row1_layout)

        # Row 2: Probe result
        # 未选择文件时没有可展示的信息，整行默认隐藏，检测成功后再显示；
        # show_file_info=False 时不创建该行，探测结果只留给页面用
        if show_file_info:
            probe_result_display_prefix = create_label(
                text=i18n.t(f"{I18N_Prefix}.ui_ffprobe_inspect_prefix")
            )

            probe_result_display_help = create_help_icon(
                i18n.t(f"{I18N_Prefix}.ui_ffprobe_inspect_help")
            )

            self.probe_result_display_label = create_label(expand=True)

            row2_layout = QHBoxLayout()
            row2_layout.setSpacing(_ROW_SPACING)
            row2_layout.setContentsMargins(0, 0, 0, 0)
            row2_layout.addWidget(probe_result_display_prefix)
            row2_layout.addWidget(probe_result_display_help)
            row2_layout.addWidget(self.probe_result_display_label)

            # 用容器包住信息行，方便整体显示/隐藏
            self.probe_result_row = QWidget()
            self.probe_result_row.setLayout(row2_layout)
            self.probe_result_row.setVisible(False)
            layout.addWidget(self.probe_result_row)

    def _on_input_file_selected(self, selected_file_path: str) -> None:

        result = FFprobeInspect.inspect_media(selected_file_path)
        if not result.is_ok:
            # reset
            self._update_probe_result_row(None)
            self.selected_file_duration = None
            self.selected_file_type = MediaType.UNKNOWN
            self.selected_video_fps = None
            # 详细 OpResult 留给页面写日志，弹窗只给可读提示
            self.last_error_detail = print_op_result(result)
            error_msg = i18n.t(f"{I18N_Prefix}.warning_ffprobe_inspect_failed")
            self.media_loaded.emit(error_msg)
            return

        # ok
        ffprobe_result = result.value
        # 更新公共变量
        self.selected_file_duration = ffprobe_result.duration
        self.selected_file_type = ffprobe_result.media_type

        raw_fps = ffprobe_result.video_stream.get("avg_frame_rate")
        try:
            if raw_fps is not None:
                s = str(raw_fps).strip()
                if "/" in s:
                    num, denom = s.split("/")
                    self.selected_video_fps = float(num) / float(denom)
                else:
                    self.selected_video_fps = float(s)
            else:
                self.selected_video_fps = None
        except Exception:
            self.selected_video_fps = None
        # 显示检测结果
        self._update_probe_result_row(self._build_probe_result_text(ffprobe_result))
        self.last_error_detail = ""
        # emit signal
        self.media_loaded.emit("")

    def _build_probe_result_text(self, result: FFprobeInspectResult) -> str:

        video_info = result.video_stream.get("info_str", "")

        if video_info:
            video_line = (
                i18n.t(f"{I18N_Prefix}.ui_video_stream_info_prefix") + video_info
            )
        else:
            video_line = i18n.t(f"{I18N_Prefix}.ui_no_video_stream_info")

        audio_info = result.audio_stream.get("info_str", "")

        if audio_info:
            audio_line = (
                i18n.t(f"{I18N_Prefix}.ui_audio_stream_info_prefix") + audio_info
            )
        else:
            audio_line = i18n.t(f"{I18N_Prefix}.ui_no_audio_stream_info")

        return f"{video_line}\n{audio_line}"

    def _update_probe_result_row(self, text: str | None) -> None:
        """刷新「文件信息」行；text 为空时隐藏。该行不存在（show_file_info=False）时跳过。"""

        if self.probe_result_row is None:
            return
        self.probe_result_display_label.setText(text or "")
        self.probe_result_row.setVisible(bool(text))

    def get_path(self) -> str:
        return str(self.input_file_path_display_line_edit.text()).strip()

    def reset(self) -> None:
        self.input_file_path_display_line_edit.clear()
        self._update_probe_result_row(None)
        self.selected_file_duration = None
        self.selected_file_type = MediaType.UNKNOWN
        self.selected_video_fps = None
        self.last_error_detail = ""

    def set_path(self, path: str) -> None:
        """编程方式设置文件路径并自动触发 ffprobe 检测"""
        self.input_file_path_display_line_edit.setText(path)
        if path:
            self._on_input_file_selected(path)
        else:
            self.reset()
