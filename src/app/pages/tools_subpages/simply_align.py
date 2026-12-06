from pathlib import Path

import i18n
from PyQt6.QtWidgets import QVBoxLayout

from src.core.build_worker_cmd import build_cmd_head_python_exe
from src.core.schemas.media_config import MediaConfig_Definitions as M_Defs
from src.core.schemas.media_config import MediaType
from src.core.schemas.op_result import OpResult, err, ok, print_op_result
from src.core.tools import FFprobeInspect, show_confirm_dialog, show_notify_dialog
from src.services import MediaPipeline, PathManage, process_manager_api

from ...ui_style import UI_Style
from ...widgets import (
    MediaInputProbeWidget,
    create_check_box,
    create_divider,
    create_file_selection_row,
    create_floating_notification,
    create_help_icon,
    create_label,
    create_line_edit,
    create_stated_button,
)
from ..base_output_page import BaseOutputPage

I18N_Prefix = "app.tools_subpages.arcade_timing"
I18N_Simply_Align_Prefix = "app.tools_subpages.simply_align"


# audio_align_worker 通过 --result-json 回传 {"offset_sec": ..., "action": ...}：
# delay → 正，trim → 负，aligned → 0
def extract_offset_sec(worker_result: OpResult | None) -> float | None:
    """从 audio_align_worker 的结构化结果中取出带符号偏移秒数。"""

    if worker_result is None or not worker_result.is_ok:
        return None

    value = worker_result.value
    if not isinstance(value, dict):
        return None

    raw_offset = value.get("offset_sec")
    if not isinstance(raw_offset, (int, float)) or isinstance(raw_offset, bool):
        return None

    return float(raw_offset)


def worker_result_failure_detail(ended) -> str | None:
    """worker 结果失败时给日志补一条可读说明。"""

    worker_result = getattr(ended, "result", None)
    if worker_result is not None and not worker_result.is_ok:
        return worker_result.error_msg or None
    return None


def build_edit_media_raw_data(
    target_path_str: str,
    target_media_type: MediaType,
    target_duration: float,
    offset_action: str | None,
    offset_value_sec: float | None,
    output_suffix: str | None = None,
) -> OpResult[tuple[dict, Path]]:
    """构建一键编辑媒体的 raw_data 和输出路径，包含完整参数校验。

    Args:
        target_path_str: 目标文件路径
        target_media_type: 目标文件的媒体类型
        target_duration: 目标文件的时长（秒）
        offset_action: "delay" 或 "trim"
        offset_value_sec: offset 秒绝对值
        output_suffix: 输出文件名后缀 (可选)
    Returns:
        OpResult[(raw_data, output_path)]
    """

    # 校验目标文件
    target_path_str = target_path_str.strip()
    if not target_path_str:
        return err(i18n.t(f"{I18N_Simply_Align_Prefix}.warning_target_file_required"))

    target_path = Path(target_path_str)
    if not target_path.is_file():
        return err(i18n.t(f"{I18N_Simply_Align_Prefix}.warning_target_file_missing"))

    # 校验媒体类型
    if target_media_type == MediaType.UNKNOWN:
        return err(i18n.t(f"{I18N_Simply_Align_Prefix}.warning_offset_not_ready"))

    # 校验 action
    if offset_action == "aligned" or offset_value_sec == 0:
        return err(i18n.t(f"{I18N_Simply_Align_Prefix}.notice_skip_zero_offset"))

    # 校验 offset
    if offset_action is None or offset_value_sec is None:
        return err(i18n.t(f"{I18N_Simply_Align_Prefix}.warning_offset_not_ready"))

    # 确定输出 audio_format
    res = M_Defs.get_audio_format_by_media_type(target_media_type)
    if not res.is_ok:
        return err("Failed to determine audio format", inner=res)
    audio_format_default, _ = res.value

    if target_media_type == MediaType.AUDIO and target_path.suffix.lower() == ".mp3":
        audio_format = "mp3"  # 特殊处理 mp3
    else:
        audio_format = audio_format_default

    # 构建输出路径
    output_filename = f"{target_path.stem}{output_suffix}" if output_suffix else None
    res = M_Defs.build_full_output_path(str(target_path), output_filename, audio_format)
    if not res.is_ok:
        return err(
            i18n.t(
                f"{I18N_Simply_Align_Prefix}.warning_build_output_path_failed",
                error=print_op_result(res),
            )
        )
    output_path = Path(res.value[0])

    # 组装 raw_data
    offset_sec = round(offset_value_sec, 3)
    raw_data = {
        M_Defs.media_type.key: target_media_type,
        M_Defs.duration.key: target_duration,
        M_Defs.input_path.key: str(target_path),
        M_Defs.output_path.key: str(output_path),
        M_Defs.pad_start.key: offset_sec if offset_action == "delay" else None,
        M_Defs.start.key: offset_sec if offset_action == "trim" else None,
    }

    return ok((raw_data, output_path))


class SimplyAlignPage(BaseOutputPage):
    def setup_content(self):

        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(UI_Style.row_spacing)

        self.reference_path_display = None
        self.target_media_input = None
        self._reference_media_type = MediaType.UNKNOWN
        self._reference_probe_detail = ""

        self.run_button = None
        self.offset_label = None

        self._active_runner_id = None
        self._active_media_runner_id = None
        self._media_output_path = None
        # 生成视频按钮的重入保护：确认框内部是嵌套事件循环，期间按钮仍可点击
        self._is_generating_video = False
        self._offset_action = None
        self._offset_value_sec = None

        self.quick_export_divider = None
        self.quick_trim_label = None
        self.quick_trim_line_edit = None
        self.quick_delay_label = None
        self.quick_delay_line_edit = None
        self.generate_video_label = None
        self.generate_video_button = None
        self.center_crop_label = None
        self.center_crop_check_box = None
        self.center_crop_help = None

        self._build_file_section()
        self._build_action_section()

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
                help_text=i18n.t(f"{I18N_Simply_Align_Prefix}.ui_reference_file_help"),
                on_button_clicked_handler=self._on_reference_file_selected,
            )
        )
        self.create_row(reference_button, reference_help, self.reference_path_display)

        self.target_media_input = MediaInputProbeWidget(
            select_file_button_help=i18n.t(
                f"{I18N_Simply_Align_Prefix}.ui_target_file_help"
            ),
            select_file_button_text=i18n.t(f"{I18N_Prefix}.ui_target_file_button"),
        )
        self.content_layout.addWidget(self.target_media_input)

        self.reference_path_display.textChanged.connect(
            lambda: self._set_quick_export_visible(False)
        )
        self.reference_path_display.textChanged.connect(self._on_reference_file_changed)
        self.target_media_input.media_loaded.connect(self.on_target_input_selected)

    def _build_action_section(self) -> None:
        # Action button + offset display
        self.run_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_run_button"), isbig=True
        )
        self.offset_label = create_label(bold=True)
        self.offset_help_icon = create_help_icon(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_offset_help")
        )
        self.content_layout.addSpacing(UI_Style.widget_spacing)
        self.create_row(
            self.run_button, self.offset_label, self.offset_help_icon, add_stretch=True
        )

        # Quick export: divider
        self.quick_export_divider = create_divider(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_quick_export_divider")
        )
        self.content_layout.addWidget(self.quick_export_divider)

        # Quick export: trim
        self.quick_trim_label = create_label(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_quick_trim_label")
        )
        self.quick_trim_line_edit = create_line_edit(validator="float", length=100)

        # Quick export: delay
        self.quick_delay_label = create_label(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_quick_delay_label")
        )
        self.quick_delay_line_edit = create_line_edit(validator="float", length=100)

        self.generate_video_label = create_label(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_generate_video_label")
        )
        self.generate_video_button = create_stated_button(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_generate_video_button")
        )

        self.center_crop_label = create_label(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_center_crop_label")
        )
        self.center_crop_check_box = create_check_box(M_Defs.video_center_crop.default)
        self.center_crop_help = create_help_icon(
            i18n.t(f"{I18N_Simply_Align_Prefix}.ui_center_crop_help")
        )

        self.create_row(
            self.quick_trim_label,
            self.quick_trim_line_edit,
            self.quick_delay_label,
            self.quick_delay_line_edit,
            self.generate_video_label,
            self.generate_video_button,
            self.center_crop_label,
            self.center_crop_check_box,
            self.center_crop_help,
            add_stretch=True,
        )

        self.run_button.clicked.connect(self.on_run_clicked)
        self.generate_video_button.clicked.connect(self.on_generate_video_clicked)
        self._set_quick_export_visible(False)

    def on_target_input_selected(self, error_msg: str) -> None:
        self._set_quick_export_visible(False)
        if len(error_msg) > 0:
            self.append_output_log(
                self.target_media_input.last_error_detail or error_msg
            )
            show_notify_dialog(
                i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"), error_msg
            )

    def _on_reference_file_changed(self, text: str) -> None:
        path = text.strip()
        if not path:
            self._reference_media_type = MediaType.UNKNOWN
            self._reference_probe_detail = ""
            return
        result = FFprobeInspect.inspect_media(path)
        if result.is_ok:
            self._reference_media_type = result.value.media_type
            self._reference_probe_detail = ""
        else:
            self._reference_media_type = MediaType.UNKNOWN
            self._reference_probe_detail = print_op_result(result)

    def _on_reference_file_selected(self, _path: str) -> None:
        """文件对话框选完基准文件后，探测失败给一次可读提示。"""

        if self._reference_media_type != MediaType.UNKNOWN:
            return
        self.append_output_log(self._reference_probe_detail)
        show_notify_dialog(
            i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"),
            i18n.t(
                "app.widgets.media_input_probe_widget.warning_ffprobe_inspect_failed"
            ),
        )

    def set_files_and_auto_run(self, reference_path: str, target_path: str) -> None:
        """编程方式设置基准文件和目标文件，并自动开始分析"""
        self.reference_path_display.setText(reference_path)  # 触发探测
        self.target_media_input.set_path(target_path)
        # 目标探测失败时 on_target_input_selected 已经提示过，不再继续自动分析
        if self.target_media_input.selected_file_type == MediaType.UNKNOWN:
            return
        res = self._parse_inputs()
        if not res.is_ok:
            show_notify_dialog(
                i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"), res.error_msg
            )
            return
        self.on_run_clicked()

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

        return ok(
            {
                "reference_file": reference_file,
                "target_file": target_file,
            }
        )

    def on_run_clicked(self) -> None:
        if self._active_runner_id:
            return

        self.run_button.setEnabled(False)
        self.offset_label.setText("")
        self._set_quick_export_visible(False)

        try:
            res = self._parse_inputs()
            if not res.is_ok:
                show_notify_dialog(
                    i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"), res.error_msg
                )
                return

            data = res.value
            cmd = build_cmd_head_python_exe(PathManage.AUDIO_ALIGN_WORKER_PATH)
            cmd.extend(
                [
                    "true",  # is_simply_align
                    str(data["reference_file"]),
                    str(data["target_file"]),
                ]
            )

            self.output_widget.append_text(i18n.t(f"{I18N_Prefix}.notice_run_start"))

            result = process_manager_api.start(cmd, need_result=True)
            if not result.is_ok:
                show_notify_dialog(
                    i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"),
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
            return

        # Handle media (generate video) task
        if self._active_media_runner_id and runner_id == self._active_media_runner_id:
            self._active_media_runner_id = None
            self.generate_video_button.setEnabled(True)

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
                    i18n.t(
                        f"{I18N_Simply_Align_Prefix}.warning_video_generate_failed_log"
                    )
                )
                return

            output_path_str = (
                str(self._media_output_path) if self._media_output_path else "?"
            )
            self.output_widget.append_text(
                i18n.t(
                    f"{I18N_Simply_Align_Prefix}.notice_video_generate_success",
                    output_path=output_path_str,
                )
            )
            return

    def _try_apply_offset(self, worker_result: OpResult) -> None:
        offset = extract_offset_sec(worker_result)

        if offset is None:
            self.output_widget.append_text(
                i18n.t(f"{I18N_Simply_Align_Prefix}.notice_offset_parse_failed")
            )
            self._offset_action = None
            self._offset_value_sec = None
            self.offset_label.hide()
            self.offset_help_icon.hide()
            self._set_quick_export_visible(False)
            return

        if offset == 0:
            self._offset_action = "aligned"
            self._offset_value_sec = 0.0
            self.offset_label.hide()
            self.offset_help_icon.hide()
            self._set_quick_export_visible(False)
            return

        if offset > 0:  # delay
            self._offset_action = "delay"
            self._offset_value_sec = offset
            self.offset_label.setText(f"  Offset: delay {offset:.3f} sec ")
            self.quick_delay_line_edit.setText(f"{offset:.3f}")
        else:  # trim
            value = abs(offset)
            self._offset_action = "trim"
            self._offset_value_sec = value
            self.offset_label.setText(f"  Offset: trim {value:.3f} sec ")
            self.quick_trim_line_edit.setText(f"{value:.3f}")
        self.offset_label.show()
        self.offset_help_icon.show()
        self._set_quick_export_visible(True)

    def _set_quick_export_visible(self, is_show: bool) -> None:
        if is_show:
            target_type = self.target_media_input.selected_file_type
            if target_type not in (
                MediaType.VIDEO_WITH_AUDIO,
                MediaType.VIDEO_WITHOUT_AUDIO,
            ):
                return
            self.offset_label.show()
            self.offset_help_icon.show()
            self.quick_export_divider.show()
            self.generate_video_label.show()
            self.generate_video_button.show()
            self.center_crop_label.show()
            self.center_crop_check_box.show()
            self.center_crop_help.show()
            # 根据 action 显示对应控件
            if self._offset_action == "trim":
                self.quick_trim_label.show()
                self.quick_trim_line_edit.show()
                self.quick_delay_label.hide()
                self.quick_delay_line_edit.hide()
            else:
                self.quick_delay_label.show()
                self.quick_delay_line_edit.show()
                self.quick_trim_label.hide()
                self.quick_trim_line_edit.hide()
        else:
            self.offset_label.hide()
            self.offset_help_icon.hide()
            self.quick_export_divider.hide()
            self.quick_trim_label.hide()
            self.quick_trim_line_edit.hide()
            self.quick_delay_label.hide()
            self.quick_delay_line_edit.hide()
            self.generate_video_label.hide()
            self.generate_video_button.hide()
            self.center_crop_label.hide()
            self.center_crop_check_box.hide()
            self.center_crop_help.hide()
            # 隐藏即视为一轮快速导出结束，重置勾选状态，下次出现时回到默认值
            self.center_crop_check_box.setChecked(M_Defs.video_center_crop.default)

    def _get_sync_output_path(self, target_path: Path) -> Path:
        """获取输出路径，若 sync.mp4 已存在则询问是否删除，否则加后缀 < _int >"""
        sync_path = target_path.parent / "sync.mp4"
        if not sync_path.exists():
            return sync_path

        title = i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title")
        prompt = i18n.t(
            f"{I18N_Simply_Align_Prefix}.warning_sync_file_exists", path=str(sync_path)
        )

        # 用户选择删除
        if show_confirm_dialog(title, prompt):
            try:
                from src.app.pages.majdata_page import MajdataPage

                MajdataPage.try_unload_video_if_matches(target_path)
                sync_path.unlink()
            except Exception as e:
                print(f'Failed to delete "{sync_path}": {e}')
            return sync_path

        # 用户选择不删除，加后缀
        for i in range(1, 1000):
            candidate = target_path.parent / f"sync_{i}.mp4"
            if not candidate.exists():
                return candidate
        return target_path.parent / "sync.mp4"

    def on_generate_video_clicked(self) -> None:
        """按钮入口，只负责重入保护。

        _get_sync_output_path() 会弹确认框（内部是嵌套事件循环），期间按钮仍可点击；
        没有这层保护就会叠窗并重复提交任务。
        """
        if self._is_generating_video:
            return
        self._is_generating_video = True
        try:
            self._do_generate_video_clicked()
        finally:
            self._is_generating_video = False

    def _do_generate_video_clicked(self) -> None:
        if not self._offset_action:
            return
        # 从当前激活的 line edit 读取用户修改后的值
        active_edit = (
            self.quick_trim_line_edit
            if self._offset_action == "trim"
            else self.quick_delay_line_edit
        )
        try:
            offset_sec = float(active_edit.text().strip())
        except Exception:
            return
        if offset_sec < 0:
            show_notify_dialog(
                i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"),
                i18n.t(f"{I18N_Simply_Align_Prefix}.warning_negative_quick_offset"),
            )
            return

        target_file = self.target_media_input.get_path().strip()
        if not target_file:
            return

        target_path = Path(target_file)
        if not target_path.is_file():
            return

        target_media_type = self.target_media_input.selected_file_type
        if target_media_type not in (
            MediaType.VIDEO_WITH_AUDIO,
            MediaType.VIDEO_WITHOUT_AUDIO,
        ):
            return

        target_duration = self.target_media_input.selected_file_duration

        raw_fps = self.target_media_input.selected_video_fps
        if raw_fps is not None and raw_fps > 130:  # 允许有一点波动
            video_fps = 120  # 最高 120 帧
        else:
            video_fps = None  # 保持原始帧率

        output_path = self._get_sync_output_path(target_path)

        offset_sec = round(offset_sec, 3)
        pad_start = offset_sec if self._offset_action == "delay" else None
        start = offset_sec if self._offset_action == "trim" else None

        raw_data = {
            M_Defs.media_type.key: target_media_type,
            M_Defs.input_path.key: str(target_path),
            M_Defs.output_path.key: str(output_path),
            M_Defs.duration.key: target_duration,
            M_Defs.video_side_resolution.key: 480,
            M_Defs.video_center_crop.key: self.center_crop_check_box.isChecked(),
            M_Defs.video_fps.key: video_fps,
            M_Defs.video_gop_optimize.key: True,
            M_Defs.pad_start.key: pad_start,
            M_Defs.start.key: start,
        }

        self.generate_video_button.setEnabled(False)
        self._media_output_path = output_path
        self.output_widget.append_text(
            i18n.t(f"{I18N_Simply_Align_Prefix}.notice_video_generate_start")
        )

        try:
            result = MediaPipeline.submit_task(
                raw_data, f"simply_align {target_path.name}"
            )
            if not result.is_ok:
                show_notify_dialog(
                    i18n.t(f"{I18N_Simply_Align_Prefix}.dialog_title"),
                    i18n.t(
                        f"{I18N_Simply_Align_Prefix}.warning_video_generate_failed",
                        error=print_op_result(result),
                    ),
                )
                self.output_widget.append_text(
                    i18n.t(
                        f"{I18N_Simply_Align_Prefix}.warning_video_generate_failed_log"
                    )
                )
                return

            runner_id = result.value[0]
            self._active_media_runner_id = runner_id
            self.output_widget.bind_current_runner_id(runner_id)

            message = i18n.t(
                "app.tools_subpages.run_ffmpeg.notice_task_submit_success",
                task_id=runner_id,
            )
            create_floating_notification(message, self.window())

        finally:
            if not self._active_media_runner_id:
                self.generate_video_button.setEnabled(True)
