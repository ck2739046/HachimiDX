from pathlib import Path

import i18n
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QVBoxLayout

from src.core.build_worker_cmd import build_cmd_head_python_exe
from src.core.schemas.media_config import MediaType
from src.core.schemas.op_result import OpResult, err, ok, print_op_result
from src.core.tools import FFprobeInspect, show_notify_dialog
from src.services import MediaPipeline, PathManage, process_manager_api

from ...ui_style import UI_Style
from ...widgets import (
    MediaInputProbeWidget,
    ScrollableImageLabel,
    create_combo_box,
    create_divider,
    create_file_selection_row,
    create_floating_notification,
    create_help_icon,
    create_label,
    create_line_edit,
    create_stated_button,
)
from ..base_output_page import BaseOutputPage
from .simply_align import (
    build_edit_media_raw_data,
    extract_offset_sec,
    worker_result_failure_detail,
)

I18N_Prefix = "app.tools_subpages.arcade_timing"

# 初始 BPM 的有效范围（与提交前校验共用）
BPM_MIN = 30
BPM_MAX = 400


class ArcadeTimingPage(BaseOutputPage):
    request_simply_align = pyqtSignal(str, str)

    def setup_content(self):
        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(UI_Style.row_spacing)

        self.reference_path_display = None
        self.target_media_input = None
        self._reference_media_type = MediaType.UNKNOWN
        self._reference_probe_detail = ""

        self.bpm_line_edit = None
        self.click_count_combo_box = None
        self.click_start_time_line_edit = None

        self.run_button = None
        self.offset_label = None
        self.edit_target_button = None
        self.video_align_button = None

        self.waveform_label = None
        self._offset_action = None
        self._offset_value_sec = None

        self._active_runner_id = None
        self._active_media_runner_id = None
        self._media_output_path = None

        self._build_file_section()
        self._build_param_section()
        self._build_preview_section()

        process_manager_api.get_signals().runner_output.connect(
            self.output_widget.handle_process_output
        )
        process_manager_api.get_signals().runner_ended.connect(
            self.output_widget.handle_process_ended
        )
        process_manager_api.get_signals().runner_ended.connect(self._on_runner_ended)

        self.content_layout.addStretch()

    def _build_file_section(self) -> None:
        self.content_layout.addWidget(
            create_divider(i18n.t(f"{I18N_Prefix}.ui_select_file_divider"))
        )

        reference_button, self.reference_path_display, reference_help = (
            create_file_selection_row(
                button_text=i18n.t(f"{I18N_Prefix}.ui_reference_file_button"),
                help_text=i18n.t(f"{I18N_Prefix}.ui_reference_file_help"),
                on_button_clicked_handler=self._on_reference_file_selected,
            )
        )
        self.create_row(reference_button, reference_help, self.reference_path_display)

        self.target_media_input = MediaInputProbeWidget(
            select_file_button_help=i18n.t(f"{I18N_Prefix}.ui_target_file_help"),
            select_file_button_text=i18n.t(f"{I18N_Prefix}.ui_target_file_button"),
            show_file_info=False,
        )
        self.target_media_input.media_loaded.connect(self.on_target_input_selected)
        self.content_layout.addWidget(self.target_media_input)
        self.reference_path_display.textChanged.connect(self._on_reference_file_changed)

    def on_target_input_selected(self, error_msg: str) -> None:
        self._on_file_changed()
        if len(error_msg) > 0:
            self.append_output_log(
                self.target_media_input.last_error_detail or error_msg
            )
            show_notify_dialog(i18n.t(f"{I18N_Prefix}.dialog_title"), error_msg)

    def _on_reference_file_changed(self, text: str) -> None:
        path = text.strip()
        if not path:
            self._reference_media_type = MediaType.UNKNOWN
            self._reference_probe_detail = ""
            self._on_file_changed()
            return
        result = FFprobeInspect.inspect_media(path)
        if result.is_ok:
            self._reference_media_type = result.value.media_type
            self._reference_probe_detail = ""
        else:
            self._reference_media_type = MediaType.UNKNOWN
            self._reference_probe_detail = print_op_result(result)
        self._on_file_changed()

    def _on_reference_file_selected(self, _path: str) -> None:
        """文件对话框选完基准文件后，探测失败给一次可读提示。"""

        if self._reference_media_type != MediaType.UNKNOWN:
            return
        self.append_output_log(self._reference_probe_detail)
        show_notify_dialog(
            i18n.t(f"{I18N_Prefix}.dialog_title"),
            i18n.t(
                "app.widgets.media_input_probe_widget.warning_ffprobe_inspect_failed"
            ),
        )

    def _on_file_changed(self) -> None:
        """当基准文件或目标文件变更时，清除旧的分析/编辑结果"""
        self._media_output_path = None
        self._reset_result_state()

    def _reset_result_state(self) -> None:
        """重置分析结果相关 UI 状态（不涉及输入控件）"""
        self._offset_action = None
        self._offset_value_sec = None
        self.offset_label.setText("")
        self.offset_label.hide()
        self.offset_help_icon.hide()
        self.video_align_button.hide()
        self.edit_target_button.hide()
        self.waveform_label.hide()
        self.waveform_label.clear_image()

    def _build_param_section(self) -> None:
        self.content_layout.addWidget(
            create_divider(i18n.t(f"{I18N_Prefix}.ui_params_divider"))
        )

        bpm_label = create_label(i18n.t(f"{I18N_Prefix}.ui_bpm_label"))
        self.bpm_line_edit = create_line_edit(
            length=70,
            validator="float",
            placeholder=f"{BPM_MIN}~{BPM_MAX}",
        )
        bpm_help = create_help_icon(i18n.t(f"{I18N_Prefix}.ui_bpm_help"))

        click_count_label = create_label(i18n.t(f"{I18N_Prefix}.ui_click_count_label"))
        self.click_count_combo_box = create_combo_box(
            items=[str(i) for i in range(1, 10)], default_index=3, length=50
        )
        click_count_help = create_help_icon(
            i18n.t(f"{I18N_Prefix}.ui_click_count_help")
        )

        click_start_label = create_label(
            i18n.t(f"{I18N_Prefix}.ui_click_start_time_label")
        )
        self.click_start_time_line_edit = create_line_edit(
            default_text="0", length=70, validator="float"
        )
        click_start_help = create_help_icon(
            i18n.t(f"{I18N_Prefix}.ui_click_start_time_help")
        )

        self.create_row(
            bpm_label,
            self.bpm_line_edit,
            bpm_help,
            click_count_label,
            self.click_count_combo_box,
            click_count_help,
            click_start_label,
            self.click_start_time_line_edit,
            click_start_help,
            add_stretch=True,
        )

        self.content_layout.addSpacing(UI_Style.widget_spacing)
        self.run_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_run_button"), isbig=True
        )
        self.run_button.clicked.connect(self.on_run_clicked)

        self.offset_label = create_label(bold=True)
        self.offset_label.hide()

        self.offset_help_icon = create_help_icon(
            i18n.t("app.tools_subpages.simply_align.ui_offset_help")
        )
        self.offset_help_icon.hide()

        self.edit_target_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_edit_target_button")
        )
        self.edit_target_button.clicked.connect(self.on_edit_target_clicked)
        self.edit_target_button.hide()

        self.video_align_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_video_align_button")
        )
        self.video_align_button.clicked.connect(self.on_video_align_clicked)
        self.video_align_button.hide()

        self.create_row(
            self.run_button,
            self.offset_label,
            self.offset_help_icon,
            self.edit_target_button,
            self.video_align_button,
            add_stretch=True,
        )

    def _build_preview_section(self) -> None:

        self.waveform_label = ScrollableImageLabel()
        self.waveform_label.setMinimumHeight(210)
        self.waveform_label.hide()
        self.content_layout.addWidget(self.waveform_label)

    def _parse_inputs(self) -> OpResult[dict]:
        reference_file = self.reference_path_display.text().strip()
        target_file = self.target_media_input.get_path().strip()

        if not reference_file:
            return err(i18n.t(f"{I18N_Prefix}.warning_reference_file_required"))
        if not target_file:
            return err(i18n.t(f"{I18N_Prefix}.warning_target_file_required"))

        # Check both files contain audio streams
        if self._reference_media_type not in (
            MediaType.AUDIO,
            MediaType.VIDEO_WITH_AUDIO,
        ):
            return err(i18n.t(f"{I18N_Prefix}.warning_no_audio_stream_ref"))

        target_type = self.target_media_input.selected_file_type
        if target_type not in (MediaType.AUDIO, MediaType.VIDEO_WITH_AUDIO):
            return err(i18n.t(f"{I18N_Prefix}.warning_no_audio_stream_target"))

        try:
            bpm = float(
                (self.bpm_line_edit.text() if self.bpm_line_edit else "").strip()
            )
        except Exception:
            return err(
                i18n.t(
                    f"{I18N_Prefix}.warning_invalid_bpm",
                    min=BPM_MIN,
                    max=BPM_MAX,
                )
            )
        if not BPM_MIN <= bpm <= BPM_MAX:
            return err(
                i18n.t(
                    f"{I18N_Prefix}.warning_invalid_bpm",
                    min=BPM_MIN,
                    max=BPM_MAX,
                )
            )

        try:
            click_count = int((self.click_count_combo_box.currentText()).strip())
        except Exception:
            return err(i18n.t(f"{I18N_Prefix}.warning_invalid_click_count"))
        if click_count < 1:
            return err(i18n.t(f"{I18N_Prefix}.warning_invalid_click_count"))

        try:
            click_start_time = float(
                (
                    self.click_start_time_line_edit.text()
                    if self.click_start_time_line_edit
                    else ""
                ).strip()
            )
        except Exception:
            return err(i18n.t(f"{I18N_Prefix}.warning_invalid_click_start_time"))
        if click_start_time < 0:
            return err(i18n.t(f"{I18N_Prefix}.warning_invalid_click_start_time"))

        return ok(
            {
                "reference_file": reference_file,
                "target_file": target_file,
                "bpm": bpm,
                "click_count": click_count,
                "click_start_time": click_start_time,
            }
        )

    def on_run_clicked(self) -> None:
        if self._active_runner_id:
            return

        self.run_button.setEnabled(False)
        self._reset_result_state()

        try:
            res = self._parse_inputs()
            if not res.is_ok:
                show_notify_dialog(i18n.t(f"{I18N_Prefix}.dialog_title"), res.error_msg)
                return
            data = res.value

            cmd = build_cmd_head_python_exe(PathManage.AUDIO_ALIGN_WORKER_PATH)
            cmd.extend(
                [
                    "false",  # is_simply_align
                    str(data["reference_file"]),
                    str(data["target_file"]),
                    str(data["bpm"]),
                    str(data["click_count"]),
                    str(data["click_start_time"]),
                ]
            )

            self.output_widget.append_text(i18n.t(f"{I18N_Prefix}.notice_run_start"))

            result = process_manager_api.start(cmd, need_result=True)
            if not result.is_ok:
                show_notify_dialog(
                    i18n.t(f"{I18N_Prefix}.dialog_title"),
                    i18n.t(
                        f"{I18N_Prefix}.warning_worker_start_failed",
                        error=print_op_result(result),
                    ),
                )
                return

            self._active_runner_id = result.value
            self.output_widget.bind_current_runner_id(self._active_runner_id)

        finally:
            if not self._active_runner_id:
                self.run_button.setEnabled(True)

    def _on_runner_ended(self, runner_id: str, ended) -> None:
        # Handle audio align worker
        if self._active_runner_id and runner_id == self._active_runner_id:
            self._active_runner_id = None
            self.run_button.setEnabled(True)

            if getattr(ended, "cancelled", False):
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.notice_run_cancelled")
                )
                return

            failed = bool(getattr(ended, "crashed", False))
            exit_code = getattr(ended, "exit_code", None)
            if exit_code is None or exit_code != 0:
                failed = True

            if failed:
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.warning_run_failed")
                )
                return

            worker_result = getattr(ended, "result", None)
            if worker_result is None or not worker_result.is_ok:
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.warning_run_failed")
                )
                detail = worker_result_failure_detail(ended)
                if detail:
                    self.output_widget.append_text(detail)
                return

            self.output_widget.append_text(i18n.t(f"{I18N_Prefix}.notice_run_success"))

            self._try_apply_offset(worker_result)
            self._try_show_wave_image()
            return

        # Handle media (edit audio) task
        if self._active_media_runner_id and runner_id == self._active_media_runner_id:
            self._active_media_runner_id = None
            self.edit_target_button.setEnabled(True)

            if getattr(ended, "cancelled", False):
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.notice_run_cancelled")
                )
                return

            failed = bool(getattr(ended, "crashed", False))
            exit_code = getattr(ended, "exit_code", None)
            if exit_code is None or exit_code != 0:
                failed = True

            if failed:
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.warning_edit_target_failed_log")
                )
                self.video_align_button.hide()
                return

            output_path_str = (
                str(self._media_output_path) if self._media_output_path else "?"
            )
            self.output_widget.append_text(
                i18n.t(
                    f"{I18N_Prefix}.notice_edit_target_success",
                    output_path=output_path_str,
                )
            )
            self.video_align_button.show()
            return

    def _try_show_wave_image(self) -> None:

        wave_path = PathManage.TEMP_WAV_IMAGE_PATH
        if not wave_path.is_file():
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.warning_wave_not_found")
            )
            return

        pixmap = QPixmap(str(Path(wave_path)))
        if pixmap.isNull():
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.warning_wave_load_failed")
            )
            return

        self.waveform_label.set_image(pixmap)

        try:
            if wave_path.is_file():
                wave_path.unlink()
        except Exception:
            pass

    def _try_apply_offset(self, worker_result: OpResult) -> None:
        offset = extract_offset_sec(worker_result)

        if offset is None:
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.notice_offset_parse_failed")
            )
            self._offset_action = None
            self._offset_value_sec = None
            self.edit_target_button.hide()
            return

        if offset == 0:
            self._offset_action = "aligned"
            self._offset_value_sec = 0.0
            self.edit_target_button.hide()
            return

        if offset > 0:  # delay
            self._offset_action = "delay"
            self._offset_value_sec = offset
            self.offset_label.setText(f"  Offset: delay {offset:.3f} sec ")
        else:  # trim
            value = abs(offset)
            self._offset_action = "trim"
            self._offset_value_sec = value
            self.offset_label.setText(f"  Offset: trim {value:.3f} sec ")
        self.offset_label.show()
        self.offset_help_icon.show()
        self.edit_target_button.show()

    def on_edit_target_clicked(self) -> None:
        if self._active_runner_id or self._active_media_runner_id:
            return

        target_file = self.target_media_input.get_path().strip()
        target_media_type = self.target_media_input.selected_file_type
        target_duration = self.target_media_input.selected_file_duration

        data_res = build_edit_media_raw_data(
            target_file,
            target_media_type,
            target_duration,
            self._offset_action,
            self._offset_value_sec,
        )
        if not data_res.is_ok:
            show_notify_dialog(
                i18n.t(f"{I18N_Prefix}.dialog_title"),
                data_res.error_msg,
            )
            return
        raw_data, output_path = data_res.value

        self.edit_target_button.setEnabled(False)
        self.video_align_button.hide()
        self._media_output_path = output_path
        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_edit_target_start")
        )

        try:
            result = MediaPipeline.submit_task(
                raw_data, f"arcade_timing {Path(target_file).name}"
            )
            if not result.is_ok:
                show_notify_dialog(
                    i18n.t(f"{I18N_Prefix}.dialog_title"),
                    i18n.t(
                        f"{I18N_Prefix}.warning_edit_target_failed",
                        error=print_op_result(result),
                    ),
                )
                self.output_widget.append_text(
                    i18n.t(f"{I18N_Prefix}.warning_edit_target_failed_log")
                )
                return

            runner_id, _cmd_list = result.value
            self._active_media_runner_id = runner_id
            self.output_widget.bind_current_runner_id(runner_id)

            message = i18n.t(
                "app.tools_subpages.run_ffmpeg.notice_task_submit_success",
                task_id=runner_id,
            )
            create_floating_notification(message, self.window())

        finally:
            if not self._active_media_runner_id:
                self.edit_target_button.setEnabled(True)

    def on_video_align_clicked(self) -> None:
        """一键对齐视频：跳转到 Simply Align 页面，自动填充文件并开始分析"""
        if not self._media_output_path or not self._media_output_path.is_file():
            show_notify_dialog(
                i18n.t(f"{I18N_Prefix}.dialog_title"),
                i18n.t(f"{I18N_Prefix}.warning_offset_not_ready"),
            )
            return

        reference_path = self.reference_path_display.text().strip()
        if not reference_path:
            show_notify_dialog(
                i18n.t(f"{I18N_Prefix}.dialog_title"),
                i18n.t(f"{I18N_Prefix}.warning_reference_file_required"),
            )
            return

        self.request_simply_align.emit(str(self._media_output_path), reference_path)
