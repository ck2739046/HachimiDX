import traceback

import i18n
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from src.core.schemas.media_config import MediaConfig_Definition, MediaType
from src.core.schemas.media_config import MediaConfig_Definitions as M_Defs
from src.core.schemas.op_result import OpResult, err, ok, print_op_result
from src.core.schemas.options import labeled_options
from src.core.schemas.settings_config import SettingsConfig_Definitions as S_Defs
from src.core.tools import show_notify_dialog
from src.services import MediaPipeline, SettingsManage, process_manager_api

from ...ui_style import UI_Style
from ...widgets import (
    MediaInputProbeWidget,
    OverlayWidget,
    SegmentOption,
    create_check_box,
    create_combo_box,
    create_divider,
    create_floating_notification,
    create_help_icon,
    create_label,
    create_labeled_combo_box,
    create_line_edit,
    create_path_display,
    create_segmented_radio_group,
    create_stated_button,
    create_vertical_divider,
)
from ..base_output_page import BaseOutputPage


class RunFFmpegPage(BaseOutputPage):
    def setup_content(self):

        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(UI_Style.row_spacing)

        # 需要用到的公共变量
        self.media_input = None

        # video widgets
        self.video_quality_line_edit = None
        self._video_quality_encoder = None  # 质量输入框当前默认值/placeholder 对应的编码器
        self.video_resolution_combo_box = None
        self.video_center_crop_check_box = None
        self.video_center_crop_label = None
        self.video_center_crop_help = None
        self.video_fps_combo_box = None
        self.video_gop_optimize_check_box = None
        self.video_overlay = None
        # audio widgets
        self.audio_format_combo_box = None
        self.audio_bitrate_combo_box = None
        self.audio_sample_rate_segmented = None
        self.audio_volume_line_edit = None
        self.audio_overlay = None
        # common widgets
        self.common_adjust_start_line_edit = None
        self.common_end_line_edit = None
        self.common_clear_metadata_check_box = None
        # 删除音频 / 删除视频（仅 video with audio 素材显示）
        self.delete_audio_check_box = None
        self.delete_audio_row = None
        self.delete_video_check_box = None
        self.delete_video_row = None

        self.output_filename_line_edit = None
        self.output_full_path_display = None

        self.taskname_line_edit = None
        self.submit_button = None

        # 参数区所有行的左侧 label，宽度统一取其中最宽的一个
        self._param_row_labels = []

        # 第一/第二行: 输入文件选择与信息显示
        file_select_divider = create_divider(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_select_file_divider")
        )
        self.content_layout.addWidget(file_select_divider)

        self.media_input = MediaInputProbeWidget()
        self.media_input.media_loaded.connect(self.on_input_file_selected)
        self.content_layout.addWidget(self.media_input)

        self.init_ffmpeg_widgets()  # 3-5行: 参数调整区域

        # 第三-五行: 视频 / 音频 / 通用 三列并列
        params_divider = create_divider(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_params_divider")
        )
        self.content_layout.addWidget(params_divider)

        params_row = QWidget()
        params_layout = QHBoxLayout(params_row)
        params_layout.setContentsMargins(0, 0, 0, 0)
        params_layout.setSpacing(UI_Style.widget_spacing)

        video_col, video_panel, video_body = self._create_param_column()
        audio_col, audio_panel, audio_body = self._create_param_column()
        common_col, _common_panel, common_body = self._create_param_column()
        for index, column in enumerate((video_col, audio_col, common_col)):
            if index:
                params_layout.addWidget(create_vertical_divider())
            params_layout.addWidget(column, 1)
        self.content_layout.addWidget(params_row)

        # video labels
        video_quality_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_quality_label")
        )
        video_resolution_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_resolution_label")
        )
        video_center_crop_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_center_crop_label")
        )
        video_fps_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_fps_label")
        )
        video_gop_optimize_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_gop_optimize_label")
        )
        # video help icons
        video_quality_help = create_help_icon(self._video_quality_help_text())
        video_resolution_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_resolution_help")
        )
        video_center_crop_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_center_crop_help")
        )
        self.video_center_crop_label = video_center_crop_label
        self.video_center_crop_help = video_center_crop_help
        video_gop_optimize_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_video_gop_optimize_help")
        )
        # video rows
        self._add_column_row(
            video_body,
            video_quality_label,
            self.video_quality_line_edit,
            video_quality_help,
        )
        self._add_column_row(
            video_body,
            video_resolution_label,
            self.video_resolution_combo_box,
            video_resolution_help,
        )
        self._add_column_row(
            video_body,
            video_center_crop_label,
            self.video_center_crop_check_box,
            video_center_crop_help,
        )
        self._add_column_row(video_body, video_fps_label, self.video_fps_combo_box)
        self._add_column_row(
            video_body,
            video_gop_optimize_label,
            self.video_gop_optimize_check_box,
            video_gop_optimize_help,
        )
        self._update_center_crop_visibility()
        self.video_overlay = OverlayWidget(video_panel)
        self.video_overlay.show()

        # audio labels
        audio_format_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_audio_format_label")
        )
        audio_bitrate_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_audio_bitrate_label")
        )
        audio_sample_rate_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_audio_sample_rate_label")
        )
        audio_volume_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_audio_volume_label")
        )
        # audio help icons
        audio_bitrate_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_audio_bitrate_help")
        )
        # audio rows
        self._add_column_row(
            audio_body, audio_format_label, self.audio_format_combo_box
        )
        self._add_column_row(
            audio_body,
            audio_bitrate_label,
            self.audio_bitrate_combo_box,
            audio_bitrate_help,
        )
        self._add_column_row(
            audio_body,
            audio_sample_rate_label,
            self.audio_sample_rate_segmented,
        )
        self._add_column_row(
            audio_body, audio_volume_label, self.audio_volume_line_edit
        )
        self.audio_overlay = OverlayWidget(audio_panel)
        self.audio_overlay.show()

        # common labels
        adjust_start_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_adjust_start_label")
        )
        trim_end_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_trim_end_label")
        )
        clear_metadata_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_clear_metadata_label")
        )
        delete_audio_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_delete_audio_label")
        )
        delete_video_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_delete_video_label")
        )
        # common help icons
        adjust_start_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_adjust_start_help")
        )
        trim_end_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_trim_end_help")
        )
        # common rows
        self._add_column_row(
            common_body,
            adjust_start_label,
            self.common_adjust_start_line_edit,
            adjust_start_help,
        )
        self._add_column_row(
            common_body, trim_end_label, self.common_end_line_edit, trim_end_help
        )
        self._add_column_row(
            common_body, clear_metadata_label, self.common_clear_metadata_check_box
        )
        self.delete_audio_row = self._add_column_row(
            common_body, delete_audio_label, self.delete_audio_check_box
        )
        self.delete_video_row = self._add_column_row(
            common_body, delete_video_label, self.delete_video_check_box
        )

        self._apply_param_label_width()
        # 删除音频/删除视频仅在 video with audio 素材下出现
        self._update_delete_options_visibility()

        # 导出设置固定在最底部
        self.content_layout.addStretch()

        export_divider = create_divider(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_export_divider")
        )
        self.content_layout.addWidget(export_divider)

        # 第六行: 输出文件名+完整输出路径显示
        output_filename_label = create_label(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_output_filename_label")
        )
        self.output_filename_line_edit = create_line_edit(length=280)
        output_filename_help = create_help_icon(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_output_filename_help")
        )
        self.output_full_path_display = create_path_display()
        self.create_row(
            output_filename_label,
            self.output_filename_line_edit,
            output_filename_help,
            self.output_full_path_display,
        )

        # 第七行：submit按钮 + taskname输入框
        self.taskname_line_edit = create_line_edit(
            length=200,
            placeholder=i18n.t("app.tools_subpages.run_ffmpeg.ui_taskname_placeholder"),
        )
        self.submit_button = create_stated_button(
            i18n.t("app.tools_subpages.run_ffmpeg.ui_submit_button"), isbig=True
        )
        self.content_layout.addSpacing(UI_Style.widget_spacing)
        self.create_row(self.submit_button, self.taskname_line_edit, add_stretch=True)

        self.delete_audio_check_box.toggled.connect(self._on_delete_option_toggled)
        self.delete_video_check_box.toggled.connect(self._on_delete_option_toggled)

        self.video_resolution_combo_box.currentTextChanged.connect(
            self._update_center_crop_visibility
        )

        self.output_filename_line_edit.textChanged.connect(
            self.update_output_full_path_display
        )

        self.audio_format_combo_box.currentTextChanged.connect(
            self.update_output_full_path_display
        )

        self.submit_button.clicked.connect(self.on_submit_clicked)

        # Connect runner output signals to our output widget
        process_manager_api.get_signals().runner_output.connect(
            self.output_widget.handle_process_output
        )
        process_manager_api.get_signals().runner_ended.connect(
            self.output_widget.handle_process_ended
        )

    def on_input_file_selected(self, err_msg: str) -> None:
        """
        第一行. 文件选择按钮 on clicked hanlder
        选择文件后检测媒体信息的后续逻辑
        """

        probe_failed = len(err_msg) > 0

        # reset first
        self.delete_audio_check_box.blockSignals(True)
        self.delete_audio_check_box.setChecked(False)
        self.delete_audio_check_box.blockSignals(False)
        self.delete_video_check_box.blockSignals(True)
        self.delete_video_check_box.setChecked(False)
        self.delete_video_check_box.blockSignals(False)
        # 按新素材类型刷新删除音频/删除视频选项的显隐
        self._update_delete_options_visibility()
        self.video_overlay.show()
        self.audio_overlay.show()
        # 根据媒体类型和删除音频状态刷新启用关系。
        self.update_media_panel_state()

        if probe_failed:
            # 详细检测结果写入日志，弹窗只给用户可读提示
            self.append_output_log(self.media_input.last_error_detail or err_msg)
            self.audio_format_combo_box.blockSignals(True)
            self.audio_format_combo_box.clear()
            self.audio_format_combo_box.blockSignals(False)
            self.output_full_path_display.setText("")
            self.output_filename_line_edit.clear()
            show_notify_dialog(
                i18n.t("app.tools_subpages.run_ffmpeg.dialog_title"), err_msg
            )
            return

        # 更新音频codec/bitrate可选项
        self.update_audio_format_combo_box()
        # 编码器可能被改过, 加载新文件时重新对齐视频质量默认值与占位提示
        self._sync_video_quality_input()
        # 更新完整输出路径显示
        res = self.update_output_full_path_display(use_empty=True)  # reset
        # 因为默认输出文件名输入框是空的，更换文件后要更新一下提示用户
        if res.is_ok:
            final_output_filename = res.value
            self.output_filename_line_edit.setText(final_output_filename)

    def update_media_panel_state(self) -> None:
        """根据 media_type 和 delete_audio/delete_video 刷新 video/audio 参数区可用状态。"""

        media_type = self.media_input.selected_file_type

        enable_video = self._uses_video_stream()
        enable_audio = media_type in (MediaType.VIDEO_WITH_AUDIO, MediaType.AUDIO)

        # 删除音频时禁用 audio 参数区
        if enable_video and self.delete_audio_check_box.isChecked():
            enable_audio = False

        if enable_video:
            self.video_overlay.hide()
        else:
            self.video_overlay.show()

        if enable_audio:
            self.audio_overlay.hide()
        else:
            self.audio_overlay.show()

    def _update_delete_options_visibility(self) -> None:
        """删除音频/删除视频仅在素材同时包含视频与音频时出现。"""

        show = self.media_input.selected_file_type == MediaType.VIDEO_WITH_AUDIO

        for row in (self.delete_audio_row, self.delete_video_row):
            row.setVisible(show)

        if show:
            return

        # 隐藏时同步复位，避免旧勾选状态被提交
        for check_box in (self.delete_audio_check_box, self.delete_video_check_box):
            check_box.blockSignals(True)
            check_box.setChecked(False)
            check_box.blockSignals(False)

    def _update_center_crop_visibility(self, *_) -> None:
        """分辨率选第一项（保持不变）时居中裁剪不生效，隐藏对应控件。"""

        is_unchanged = self.video_resolution_combo_box.currentData() == 0

        for widget in (
            self.video_center_crop_label,
            self.video_center_crop_check_box,
            self.video_center_crop_help,
        ):
            widget.setVisible(not is_unchanged)

        # 整行一起隐藏，否则布局会留下空行间距
        self.video_center_crop_label.parentWidget().setVisible(not is_unchanged)

    def _on_delete_option_toggled(self) -> None:
        """delete_audio / delete_video 互斥联动，并刷新受影响的 UI 状态。"""

        sender = self.sender()

        # 互斥：勾选一方时取消另一方
        if (
            sender is self.delete_video_check_box
            and self.delete_video_check_box.isChecked()
        ):
            self.delete_audio_check_box.blockSignals(True)
            self.delete_audio_check_box.setChecked(False)
            self.delete_audio_check_box.blockSignals(False)
        elif (
            sender is self.delete_audio_check_box
            and self.delete_audio_check_box.isChecked()
        ):
            self.delete_video_check_box.blockSignals(True)
            self.delete_video_check_box.setChecked(False)
            self.delete_video_check_box.blockSignals(False)

        self.update_media_panel_state()
        # 删除视频会改变音频格式可选项 (aac -> mp3/ogg)
        self.update_audio_format_combo_box()

    def _create_param_column(self):
        """创建参数列: 纵向内容区。返回 (列容器, 内容控件, 内容布局)。"""

        column = QWidget()
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(UI_Style.widget_spacing)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(UI_Style.row_spacing)
        column_layout.addWidget(body)
        column_layout.addStretch()

        return column, body, body_layout

    def _add_column_row(self, body_layout, label, *widgets):
        """把一行参数加入列内容区，返回该行容器。"""

        self._param_row_labels.append(label)
        row = self.create_row(label, *widgets, add_stretch=True, add_to_layout=False)
        body_layout.addWidget(row)
        return row

    def _apply_param_label_width(self) -> None:
        """取所有行 label 中最宽的文本宽度，使三列右侧控件左对齐。"""

        widths = []
        for label in self._param_row_labels:
            label.ensurePolished()  # 否则 sizeHint 还是样式表生效前的默认字体宽度
            widths.append(label.sizeHint().width())

        if not widths:
            return

        # label 与右侧控件之间额外留 5px
        width = max(widths) + 5
        for label in self._param_row_labels:
            label.setFixedWidth(width)

    def init_ffmpeg_widgets(self):

        # video quality line edit
        # 默认值与占位提示都跟随当前视频编码器
        self._sync_video_quality_input()

        # video resolution combo box
        self.video_resolution_combo_box = create_labeled_combo_box(
            labeled_options(M_Defs.video_side_resolution),
            default_value=M_Defs.video_side_resolution.default,
            length=110,
        )
        # center crop check box
        self.video_center_crop_check_box = self._create_ffmpeg_widget(
            widget_type="check_box", param=M_Defs.video_center_crop
        )
        # video fps combo box
        self.video_fps_combo_box = create_labeled_combo_box(
            labeled_options(M_Defs.video_fps),
            default_value=M_Defs.video_fps.default,
            length=90,
        )
        # gop_optimize check box
        self.video_gop_optimize_check_box = self._create_ffmpeg_widget(
            widget_type="check_box", param=M_Defs.video_gop_optimize
        )

        # audio format combo box
        self.audio_format_combo_box = create_combo_box(length=65)
        # audio bitrate combo box
        self.audio_bitrate_combo_box = self._create_ffmpeg_widget(
            widget_type="combo_box", param=M_Defs.audio_bitrate, length=70
        )
        # audio sample rate segmented
        sample_rate_options = labeled_options(M_Defs.audio_sample_rate)
        self.audio_sample_rate_segmented = create_segmented_radio_group(
            [
                SegmentOption(label=label, value=str(value))
                for label, value in sample_rate_options
            ]
        )
        default_sample_rate = M_Defs.audio_sample_rate.default
        if default_sample_rate is not None:
            for index, (_, value) in enumerate(sample_rate_options):
                if value == default_sample_rate:
                    self.audio_sample_rate_segmented.setCurrentIndex(
                        index, animate=False
                    )
                    break
        # audio volume line edit
        min, max, default = (
            M_Defs.audio_volume.constraints["ge"],
            M_Defs.audio_volume.constraints["le"],
            M_Defs.audio_volume.default,
        )
        self.audio_volume_line_edit = create_line_edit(
            default_text=str(default),
            placeholder=f"{min}~{max}",
            length=60,
            validator="int",
        )

        # common adjust_start line edit (正数=trim_start, 负数=pad_start)
        self.common_adjust_start_line_edit = create_line_edit(
            length=70, validator="float"
        )
        # common end line edit
        self.common_end_line_edit = create_line_edit(length=70, validator="float")
        # common clear_metadata check box
        self.common_clear_metadata_check_box = self._create_ffmpeg_widget(
            widget_type="check_box", param=M_Defs.clear_metadata
        )
        # delete audio / delete video check boxes (仅 video with audio 素材使用)
        self.delete_audio_check_box = self._create_ffmpeg_widget(
            widget_type="check_box", param=M_Defs.delete_audio
        )
        self.delete_video_check_box = self._create_ffmpeg_widget(
            widget_type="check_box", param=M_Defs.delete_video
        )

    def _create_ffmpeg_widget(
        self,
        widget_type: str,
        param: MediaConfig_Definition,
        length: int | None = None,
    ):

        if widget_type == "combo_box":
            options = param.constraints["options"]
            default = param.default
            default_index = options.index(default)
            combo_box = create_combo_box(
                length=length, items=options, default_index=default_index
            )
            return combo_box

        elif widget_type == "check_box":
            default = param.default
            check_box = create_check_box(default_checked=default)
            return check_box

        return None  # 不应该发生

    @staticmethod
    def _video_quality_help_text() -> str:
        """生成质量帮助文案，列出各视频编码器自己的取值范围。"""

        specs = M_Defs.get_video_quality_specs()
        range_lines = [
            i18n.t(
                "app.tools_subpages.run_ffmpeg.ui_video_quality_range_item",
                name=encoder,
                min=min_quality,
                max=max_quality,
                default=default_quality,
            )
            for encoder, default_quality, min_quality, max_quality in specs
        ]

        return i18n.t(
            "app.tools_subpages.run_ffmpeg.ui_video_quality_help",
            ranges="\n".join(range_lines),
        )

    def _apply_video_quality_spec(
        self,
        encoder: str,
        default_quality: int,
        min_quality: int,
        max_quality: int,
    ) -> None:
        """把编码器对应的质量规格写入输入框；控件不存在时创建。"""

        placeholder = f"{min_quality}~{max_quality}"
        if self.video_quality_line_edit is None:
            self.video_quality_line_edit = create_line_edit(
                default_text=str(default_quality),
                placeholder=placeholder,
                length=60,
                validator="int",
            )
        else:
            self.video_quality_line_edit.setText(str(default_quality))
            self.video_quality_line_edit.setPlaceholderText(placeholder)

        self._video_quality_encoder = encoder

    def _sync_video_quality_input(self) -> None:
        """按当前视频编码器刷新质量输入框的默认值与占位提示。

        在首次构造控件、每次加载新视频文件、以及提交前调用：
        - 编码器与上次不同 -> 切到该编码器的默认值与占位提示；
        - 编码器与上次相同 -> 不做修改（保留用户当前输入）。
        """

        encoder_res = SettingsManage.get(S_Defs.ffmpeg_hw_encoder.key)
        if not encoder_res.is_ok:
            self.append_output_log(
                i18n.t(
                    "media_model.error_read_ffmpeg_hw_encoder_failed",
                    error=encoder_res.error_msg,
                )
            )
            # 构造阶段仍需先把控件建出来；已有控件时保留当前输入，
            # 最终质量值由 schema 在提交时校验
            if self.video_quality_line_edit is None:
                encoder = S_Defs.ffmpeg_hw_encoder.default
                self._apply_video_quality_spec(
                    encoder, *M_Defs.get_video_quality_spec(encoder)
                )
            return

        encoder = str(encoder_res.value).strip()
        default_quality, min_quality, max_quality = M_Defs.get_video_quality_spec(
            encoder
        )
        if encoder != self._video_quality_encoder:
            # 编码器变了: 质量标尺不同, 重置为该编码器的默认值与占位提示
            self._apply_video_quality_spec(
                encoder, default_quality, min_quality, max_quality
            )

    def update_audio_format_combo_box(self) -> None:
        """根据媒体类型，更新音频格式"""

        media_type = self.media_input.selected_file_type
        # 删除视频时按音频输出处理（aac → ogg/mp3）
        effective_type = media_type
        if (
            media_type == MediaType.VIDEO_WITH_AUDIO
            and self.delete_video_check_box.isChecked()
        ):
            effective_type = MediaType.AUDIO

        self.audio_format_combo_box.blockSignals(True)
        self.audio_format_combo_box.clear()

        result = M_Defs.get_audio_format_by_media_type(effective_type)
        if not result.is_ok:
            # 媒体类型未知（探测失败）时静默清空，错误提示由加载流程统一给出
            self.audio_format_combo_box.blockSignals(False)
            return

        default, options = result.value
        self.audio_format_combo_box.addItems(options)
        self.audio_format_combo_box.setCurrentText(default)
        self.audio_format_combo_box.blockSignals(False)

        # audio_format 决定输出扩展名，变化后自动同步输出路径
        self.update_output_full_path_display()

    def update_output_full_path_display(self, use_empty: bool = False) -> OpResult[str]:
        """
        根据输出文件名，更新完整输出路径显示
        返回内容：最终输出文件名（不带路径）
        """

        if use_empty is True:
            output_filename = ""
        else:
            output_filename = self.output_filename_line_edit.text().strip()

        input_path = self.media_input.get_path()
        audio_format = self.audio_format_combo_box.currentText().strip()
        # 没有有效素材（未选择 / 探测失败）时不拼路径，避免派生错误反复弹窗
        if (
            not input_path
            or not audio_format
            or self.media_input.selected_file_type == MediaType.UNKNOWN
        ):
            self.output_full_path_display.setText("")
            return err("media input is not ready")

        result = M_Defs.build_full_output_path(
            input_path=input_path,
            output_filename=output_filename,
            audio_format=audio_format,
        )
        if not result.is_ok:
            show_notify_dialog(
                i18n.t("app.tools_subpages.run_ffmpeg.dialog_title"), result.error_msg
            )
            self.output_full_path_display.setText("")
            return err(result.error_msg, inner=result)

        final_output_path, final_output_filename = result.value
        self.output_full_path_display.setText(final_output_path)
        return ok(final_output_filename)

    def _resolve_adjust_start_trim(self) -> float | None:
        """正数 → start (trim), 其他 → None"""
        v = self.common_adjust_start_line_edit.text().strip()
        try:
            f = float(v)
            return round(f, 3) if f > 0 else None
        except Exception:
            return None

    def _resolve_adjust_start_pad(self) -> float | None:
        """负数 → pad_start (绝对值), 其他 → None"""
        v = self.common_adjust_start_line_edit.text().strip()
        try:
            f = float(v)
            return round(abs(f), 3) if f < 0 else None
        except Exception:
            return None

    def _uses_video_stream(self) -> bool:
        """输出是否包含视频流（纯音频素材或勾选删除视频时为 False）。"""

        return (
            self.media_input.selected_file_type.has_video
            and not self.delete_video_check_box.isChecked()
        )

    def on_submit_clicked(self) -> None:
        """
        submit button on clicked handler
        收集数据，提交任务到调度器
        """

        def try_int(value) -> int | None:
            if value is None:
                return None
            try:
                return round(float(value))
            except (ValueError, TypeError):
                return None

        def try_float(value) -> float | None:
            if value is None:
                return None
            try:
                return float(value)
            except (ValueError, TypeError):
                return None

        try:
            self.submit_button.setEnabled(False)

            # 没有有效素材时直接提示，避免拿空的音频格式去拼输出路径
            if (
                self.media_input.selected_file_type == MediaType.UNKNOWN
                or not self.media_input.get_path()
                or not self.audio_format_combo_box.currentText().strip()
            ):
                show_notify_dialog(
                    i18n.t("app.tools_subpages.run_ffmpeg.dialog_title"),
                    i18n.t("app.tools_subpages.run_ffmpeg.warning_select_valid_media"),
                )
                return

            # 手动触发完整输出路径更新
            result = self.update_output_full_path_display()
            if not result.is_ok:
                return

            # 设置页可能改过编码器，提交前按当前编码器重新对齐默认值与占位提示
            self._sync_video_quality_input()

            # 视频质量是自由输入，用到视频流时提交原值，空值/越界由 schema 处理；
            # 输出不含视频流时传 None，由 schema 仅在视频素材上回填默认值
            video_quality: int | None = None
            if self._uses_video_stream():
                video_quality = try_int(self.video_quality_line_edit.text().strip())

            raw_data: dict = {
                # common
                M_Defs.media_type.key: self.media_input.selected_file_type,
                M_Defs.input_path.key: self.media_input.get_path() or "",
                M_Defs.output_path.key: self.output_full_path_display.text().strip()
                or "",
                # video stream
                M_Defs.video_quality.key: video_quality,
                M_Defs.video_side_resolution.key: (
                    self.video_resolution_combo_box.currentData()
                ),
                # 分辨率选保持不变项时控件被隐藏，但勾选状态会残留，此处照常提交；
                # 后端 build_ffmpeg_cmd 只在设置了目标分辨率时生成滤镜，故保持不变时该参数自然无效
                M_Defs.video_center_crop.key: self.video_center_crop_check_box.isChecked(),
                M_Defs.video_fps.key: self.video_fps_combo_box.currentData(),
                M_Defs.video_gop_optimize.key: self.video_gop_optimize_check_box.isChecked(),
                M_Defs.delete_audio.key: self.delete_audio_check_box.isChecked(),
                M_Defs.delete_video.key: self.delete_video_check_box.isChecked(),
                # audio stream
                M_Defs.audio_format.key: self.audio_format_combo_box.currentText().strip(),
                M_Defs.audio_bitrate.key: self.audio_bitrate_combo_box.currentText().strip(),
                M_Defs.audio_sample_rate.key: try_int(
                    self.audio_sample_rate_segmented.currentValue()
                ),
                M_Defs.audio_volume.key: try_int(
                    self.audio_volume_line_edit.text().strip()
                ),
                # common
                M_Defs.clear_metadata.key: self.common_clear_metadata_check_box.isChecked(),
                M_Defs.duration.key: try_float(self.media_input.selected_file_duration),
                M_Defs.pad_start.key: self._resolve_adjust_start_pad(),
                M_Defs.start.key: self._resolve_adjust_start_trim(),
                M_Defs.end.key: try_float(self.common_end_line_edit.text().strip()),
            }

            task_name = self.taskname_line_edit.text().strip()
            result = MediaPipeline.submit_task(raw_data, task_name)
            if not result.is_ok:
                reason = print_op_result(result)  # 保底
                # 尝试直接访问普通 pydantic 错误
                try:
                    root_result = result.inner.inner
                    if (
                        "validate_pydantic()" in root_result.source.lower()
                        and "pydantic validation failed"
                        in root_result.error_msg.lower()
                    ):
                        reason = root_result.error_raw
                except Exception:
                    pass
                error_msg = i18n.t(
                    "app.tools_subpages.run_ffmpeg.warning_task_submit_failed",
                    error=reason,
                )
                show_notify_dialog(
                    i18n.t("app.tools_subpages.run_ffmpeg.dialog_title"), error_msg
                )
                return

            runner_id, _cmd_list = result.value
            self.output_widget.bind_current_runner_id(runner_id)

            # 显示悬浮通知
            message = i18n.t(
                "app.tools_subpages.run_ffmpeg.notice_task_submit_success",
                task_id=runner_id,
            )
            create_floating_notification(message, self.window())

        except Exception:
            show_notify_dialog(
                i18n.t("app.tools_subpages.run_ffmpeg.dialog_title"),
                i18n.t(
                    "app.tools_subpages.run_ffmpeg.warning_unexpected_submit_error",
                    error=traceback.format_exc(),
                ),
            )
        finally:
            self.submit_button.setEnabled(True)
