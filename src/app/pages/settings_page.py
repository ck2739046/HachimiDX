from dataclasses import dataclass
from datetime import datetime
from typing import Any

import i18n
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from src.core.build_worker_cmd import build_cmd_head_python_exe
from src.core.schemas.op_result import OpResult, print_op_result
from src.core.schemas.settings_config import SettingsConfig_Definitions as S_Defs
from src.core.tools import (
    InstallAction,
    launch_install_script,
    show_confirm_dialog,
)
from src.services import (
    AppInfoManage,
    ModelInferenceManage,
    PathManage,
    SettingsManage,
    check_update,
    process_manager_api,
)

from ..ui_style import UI_Style
from ..widgets import (
    create_check_box,
    create_clickable_label,
    create_combo_box,
    create_divider,
    create_help_icon,
    create_label,
    create_outline_button,
    create_slider,
    create_stated_button,
    create_status_pill,
)
from .about_dialog import show_about_dialog
from .base_output_page import BaseOutputPage
from .settings_page_sub_model_infer import (
    InferenceDeviceItem,
    ModelInferenceView,
    device_items_from_worker_value,
    inspect_model,
)
from .settings_status import (
    EnvironmentStatus,
    FfmpegDetectStatus,
    InferenceHintStatus,
    ModelStatus,
    ffmpeg_status_text,
    status_text,
)

I18N_Prefix = "app.settings_page"

# 自动标签列：最长字段文字 + 固定留白，新增/删除行后自动重新计算
_LABEL_TEXT_OFFSET = 40

# 这些 worker 必须把结果回传给主程序（--result-json）；convert 只靠退出码 + 复检
_RESULT_WORKER_TYPES = frozenset({"check", "check_ffmpeg_encoder"})

# 语言设置的值是内部代码，界面显示可读名称
_LANGUAGE_LABELS = {
    "zh_CN": "简体中文",
    "en_US": "English",
}


@dataclass(slots=True)
class _SettingsTaskState:
    task_type: str | None = None
    runner_id: str | None = None
    backend: str | None = None

    @property
    def is_busy(self) -> bool:
        return self.runner_id is not None

    @property
    def can_cancel_check(self) -> bool:
        return self.is_busy and self.task_type == "check"

    @property
    def can_cancel_convert(self) -> bool:
        return self.is_busy and self.task_type == "convert"


@dataclass(slots=True)
class _PendingWorker:
    """旧任务被取消后要接着启动的新任务。"""

    cmd: list[str]
    worker_type: str
    backend: str | None
    action_name: str


class SettingsPage(BaseOutputPage):
    def setup_content(self):
        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(6)

        # 模型推理
        self.model_backend_combo_box = None
        self.check_model_button = None
        self.convert_model_button = None
        self.cancel_check_model_button = None
        self.cancel_convert_model_button = None
        self.environment_status_label = None
        self.model_status_label = None
        self.open_install_script_button = None
        self.inference_hint_label = None
        self.inference_device_label = None
        self.inference_device_combo_box = None
        self.model_divider = None
        self.model_backend_row = None
        self.inference_device_row = None

        # FFmpeg
        self.ffmpeg_hw_encoder_combo_box = None
        self.check_ffmpeg_encoder_button = None
        self.ffmpeg_detect_status_label = None

        # 通用
        self.check_update_checkbox = None
        self.check_update_now_button = None
        self.language_combo_box = None
        self._update_check_in_progress = False

        # 窗口
        self.ui_scale_slider = None
        self.ui_scale_display = None
        self.remember_window_state_checkbox = None
        self.reset_window_state_button = None

        self.reset_button = None

        # ---- 页面状态 ----
        self._task_state = _SettingsTaskState()
        self._pending_worker: _PendingWorker | None = None
        self._preempting_runner_id: str | None = None
        self._model_view: ModelInferenceView | None = None
        self._model_status: ModelStatus | None = None

        # 推理设置：磁盘已保存的三元组 + 本次会话的检查结果
        self._persisted_backend: str | None = None
        self._persisted_device: str | None = None
        self._persisted_device_half = False
        self._last_checked_backend: str | None = None
        self._cached_device_items: list[InferenceDeviceItem] = []

        self._ffmpeg_detect_status = FfmpegDetectStatus.IDLE

        # 普通项在磁盘上的已保存值，用于写失败时回滚控件
        self._saved_values: dict[str, Any] = {}
        # 程序化设置控件（加载/回滚/自动检测）期间抑制即时保存
        self._applying = False

        # 重启后生效的提示：初始隐藏；写成功后按“运行值 vs 保存值”决定显隐
        self._runtime_baseline: dict[str, Any] = {}
        self._restart_hint_armed: set[str] = set()
        self._restart_hint_labels: dict[str, QLabel] = {}

        self._load_keys = [
            S_Defs.model_backend.key,
            S_Defs.inference_device.key,
            S_Defs.inference_device_half.key,
            S_Defs.ffmpeg_hw_encoder.key,
            S_Defs.language.key,
            S_Defs.check_update.key,
            S_Defs.main_app_ui_scale.key,
            S_Defs.main_app_remember_window_state.key,
        ]
        self._item_labels = {
            S_Defs.model_backend.key: i18n.t(f"{I18N_Prefix}.ui_model_backend_label"),
            S_Defs.inference_device.key: i18n.t(
                f"{I18N_Prefix}.ui_inference_device_label"
            ),
            S_Defs.inference_device_half.key: i18n.t(
                f"{I18N_Prefix}.ui_inference_device_label"
            ),
            S_Defs.ffmpeg_hw_encoder.key: i18n.t(
                f"{I18N_Prefix}.ui_ffmpeg_encoder_label"
            ),
            S_Defs.language.key: i18n.t(f"{I18N_Prefix}.ui_language_label"),
            S_Defs.check_update.key: i18n.t(f"{I18N_Prefix}.ui_check_update_label"),
            S_Defs.main_app_ui_scale.key: i18n.t(f"{I18N_Prefix}.ui_ui_scale_label"),
            S_Defs.main_app_remember_window_state.key: i18n.t(
                f"{I18N_Prefix}.ui_remember_window_state_label"
            ),
        }

        # 所有字段标签会在建完表单后按当前语言的最长文字自动定宽
        self._field_labels: list[QLabel] = []

        self._build_model_section()
        self._build_ffmpeg_section()
        self._build_common_section()
        self._build_window_section()
        self._build_actions()
        self._apply_label_column_width()

        # Lite 版无模型推理功能，隐藏相关组件
        if AppInfoManage.is_lite():
            self.model_divider.setVisible(False)
            self.model_backend_row.setVisible(False)
            self.inference_device_row.setVisible(False)

        process_manager_api.get_signals().runner_output.connect(
            self.output_widget.handle_process_output
        )
        process_manager_api.get_signals().runner_ended.connect(
            self.output_widget.handle_process_ended
        )
        process_manager_api.get_signals().runner_ended.connect(self._on_runner_ended)

        self._load_settings_to_ui(initial=True)

    # ── 布局 ─────────────────────────────────────────────────────
    def _add_row(
        self, label_text: str, *controls: QWidget, add_stretch: bool = True
    ) -> tuple[QWidget, QLabel]:
        """一行「字段标签 + 控件」，标签列宽在全页构建完后自动计算。"""
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        label = create_label(label_text, color=UI_Style.COLORS["text_primary"])
        label.setFixedHeight(UI_Style.element_height)
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row_layout.addWidget(label)
        self._field_labels.append(label)

        for control in controls:
            if control is not None:
                row_layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

        if add_stretch:
            row_layout.addStretch(1)

        self.content_layout.addWidget(row)
        return row, label

    def _apply_label_column_width(self) -> None:
        """取所有字段文字的最长长度，加固定留白，统一标签列宽。"""
        if not self._field_labels:
            return
        font = self.font()
        font.setPixelSize(UI_Style.default_text_size)
        metrics = QFontMetrics(font)
        longest = max(
            metrics.horizontalAdvance(label.text()) for label in self._field_labels
        )
        column_width = longest + _LABEL_TEXT_OFFSET
        for label in self._field_labels:
            label.setFixedWidth(column_width)

    def _create_combo_from_definition(self, definition, length: int):
        options = [str(item) for item in definition.constraints["options"]]
        default_value = definition.default
        default_index = -1
        if default_value is not None:
            default_index = options.index(str(default_value))
        tooltips = definition.constraints.get("options_tooltips")
        if tooltips:
            tooltips = [
                None if key is None else i18n.t(f"{I18N_Prefix}.{key}")
                for key in tooltips
            ]
        combo = create_combo_box(
            length=length,
            items=options,
            default_index=default_index,
            show_tooltip=tooltips is not None,
            item_tooltips=tooltips,
        )
        if default_index < 0:
            combo.setCurrentIndex(-1)
        return combo

    def _set_combo_value(self, combo_box, value: str | None) -> None:
        if value is None or not str(value).strip():
            combo_box.setCurrentIndex(-1)
            return
        idx = combo_box.findText(str(value))
        if idx >= 0:
            combo_box.setCurrentIndex(idx)

    def _set_combo_data_value(self, combo_box, value: str | None) -> None:
        if value is None or not str(value).strip():
            combo_box.setCurrentIndex(-1)
            return
        idx = combo_box.findData(str(value))
        if idx >= 0:
            combo_box.setCurrentIndex(idx)

    def _create_restart_hint(self) -> QLabel:
        hint = create_label(
            i18n.t(f"{I18N_Prefix}.ui_restart_required_hint"),
            color=UI_Style.COLORS["text_secondary"],
            font_size=12,
        )
        hint.setVisible(False)
        return hint

    def _add_restart_hint(self, key: str) -> QLabel:
        hint = self._create_restart_hint()
        self._restart_hint_labels[key] = hint
        return hint

    # ── 模型推理区 ───────────────────────────────────────────────
    def _build_model_section(self) -> None:
        self.model_divider = create_divider(
            i18n.t(f"{I18N_Prefix}.ui_model_section_title")
        )
        self.content_layout.addWidget(self.model_divider)

        self.model_backend_combo_box = self._create_combo_from_definition(
            S_Defs.model_backend, length=130
        )
        self.check_model_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_check_model_button")
        )
        check_help = create_help_icon(i18n.t(f"{I18N_Prefix}.ui_check_model_tooltip"))
        self.convert_model_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_convert_model_button")
        )
        self.cancel_check_model_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_cancel_check_model_button")
        )
        self.cancel_convert_model_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_cancel_convert_model_button")
        )
        self.convert_model_button.setVisible(False)
        self.cancel_check_model_button.setVisible(False)
        self.cancel_convert_model_button.setVisible(False)

        self.environment_status_label = create_status_pill("", "success")
        self.environment_status_label.setVisible(False)
        self.model_status_label = create_status_pill("", "success")
        self.model_status_label.setVisible(False)
        self.open_install_script_button = create_stated_button(
            i18n.t(f"{I18N_Prefix}.ui_open_install_script_button")
        )
        self.open_install_script_button.setVisible(False)

        self.inference_hint_label = create_label("", font_size=12)
        self.inference_hint_label.setVisible(False)

        self.model_backend_row, _ = self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_model_backend_label"),
            self.model_backend_combo_box,
            self.check_model_button,
            self.inference_hint_label,
            self.cancel_check_model_button,
            check_help,
            self.environment_status_label,
            self.model_status_label,
            self.open_install_script_button,
        )

        self.inference_device_combo_box = create_combo_box(length=380)
        self.inference_device_row, self.inference_device_label = self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_inference_device_label"),
            self.inference_device_combo_box,
            self.convert_model_button,
            self.cancel_convert_model_button,
        )
        self.inference_device_row.setVisible(False)

        self.check_model_button.clicked.connect(self.on_check_model_clicked)
        self.convert_model_button.clicked.connect(self.on_convert_model_clicked)
        self.cancel_check_model_button.clicked.connect(
            self.on_cancel_check_model_button_clicked
        )
        self.cancel_convert_model_button.clicked.connect(
            self.on_cancel_convert_model_button_clicked
        )
        self.open_install_script_button.clicked.connect(
            self._on_open_install_script_clicked
        )
        self.model_backend_combo_box.currentTextChanged.connect(
            self._on_backend_changed
        )
        self.inference_device_combo_box.currentIndexChanged.connect(
            self._on_inference_device_changed
        )

    # ── FFmpeg 区 ────────────────────────────────────────────────
    def _build_ffmpeg_section(self) -> None:
        self.content_layout.addWidget(
            create_divider(i18n.t(f"{I18N_Prefix}.ui_ffmpeg_section_title"))
        )

        self.ffmpeg_hw_encoder_combo_box = self._create_combo_from_definition(
            S_Defs.ffmpeg_hw_encoder, length=130
        )
        self.check_ffmpeg_encoder_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_auto_detect_hw_button")
        )
        self.check_ffmpeg_encoder_button.clicked.connect(
            self.on_check_ffmpeg_encoder_clicked
        )
        auto_detect_help = create_help_icon(
            i18n.t(f"{I18N_Prefix}.ui_auto_detect_hw_help")
        )
        self.ffmpeg_detect_status_label = create_label("", font_size=12)
        self.ffmpeg_detect_status_label.setVisible(False)

        self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_ffmpeg_encoder_label"),
            self.ffmpeg_hw_encoder_combo_box,
            self.check_ffmpeg_encoder_button,
            auto_detect_help,
            self.ffmpeg_detect_status_label,
        )
        self.ffmpeg_hw_encoder_combo_box.currentIndexChanged.connect(
            self._on_ffmpeg_encoder_changed
        )
        self._set_ffmpeg_status(FfmpegDetectStatus.IDLE)

    # ── 通用设置区 ───────────────────────────────────────────────
    def _build_common_section(self) -> None:
        self.content_layout.addWidget(
            create_divider(i18n.t(f"{I18N_Prefix}.ui_general_section_title"))
        )

        self.language_combo_box = create_combo_box(length=130)
        for language_code in S_Defs.language.constraints["options"]:
            self.language_combo_box.addItem(
                _LANGUAGE_LABELS.get(language_code, language_code),
                language_code,
            )
        self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_language_label"),
            self.language_combo_box,
            self._add_restart_hint(S_Defs.language.key),
        )
        self.language_combo_box.currentIndexChanged.connect(
            self._on_language_changed
        )

        self.check_update_checkbox = create_check_box()
        self.check_update_checkbox.toggled.connect(self._on_check_update_toggled)
        self.check_update_now_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_check_update_now_button")
        )
        self.check_update_now_button.clicked.connect(self._on_check_update_now_clicked)
        self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_check_update_label"),
            self.check_update_checkbox,
            self.check_update_now_button,
        )

    # ── 窗口设置区 ───────────────────────────────────────────────
    def _build_window_section(self) -> None:
        self.content_layout.addWidget(
            create_divider(i18n.t(f"{I18N_Prefix}.ui_window_section_title"))
        )

        self.ui_scale_slider, self.ui_scale_display = create_slider(
            min_val=S_Defs.main_app_ui_scale.constraints["ge"],
            max_val=S_Defs.main_app_ui_scale.constraints["le"],
            step=5,
            default_value=S_Defs.main_app_ui_scale.default,
            slider_length=220,
            text_transform=lambda v: f" {v}%",
        )
        self.ui_scale_slider.valueCommitted.connect(self._on_ui_scale_committed)
        self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_ui_scale_label"),
            self.ui_scale_slider,
            self.ui_scale_display,
            self._add_restart_hint(S_Defs.main_app_ui_scale.key),
        )

        self.remember_window_state_checkbox = create_check_box()
        self.remember_window_state_checkbox.toggled.connect(
            self._on_remember_window_state_toggled
        )
        self.reset_window_state_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_reset_window_state_button")
        )
        self.reset_window_state_button.clicked.connect(
            self._on_reset_window_state_clicked
        )
        self._add_row(
            i18n.t(f"{I18N_Prefix}.ui_remember_window_state_label"),
            self.remember_window_state_checkbox,
            self.reset_window_state_button,
        )

    # ── 底部操作带 ───────────────────────────────────────────────
    def _build_actions(self) -> None:
        # 底部操作带固定在内容区最下方：其上方的 stretch 吸收剩余高度
        action_row = QWidget()
        action_layout = QHBoxLayout(action_row)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(8)

        about_label = create_clickable_label(
            label_text=i18n.t(f"{I18N_Prefix}.ui_about_label"),
            tooltip_text=i18n.t(f"{I18N_Prefix}.ui_about_tooltip"),
            on_click=lambda: show_about_dialog(self.window()),
            label_color=UI_Style.COLORS["text_secondary"],
            label_font_size=12,
            underline=True,
        )

        self.reset_button = create_outline_button(
            i18n.t(f"{I18N_Prefix}.ui_reset_button"),
        )

        action_layout.addStretch(1)
        action_layout.addWidget(about_label)
        action_layout.addSpacing(16)
        action_layout.addWidget(self.reset_button)

        self.content_layout.addStretch(1)
        self.content_layout.addWidget(action_row)

        self.reset_button.clicked.connect(self.on_reset_clicked)

    # ── 通用报告 ─────────────────────────────────────────────────
    def _report_failure(
        self, title: str, handling: str, result: OpResult[Any]
    ) -> None:
        """失败固定三段：报错显示、处理、原样打印整个 OpResult。"""
        self.output_widget.append_text(title)
        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.log_handling_line", handling=handling)
        )
        self.output_widget.append_text(print_op_result(result))

    def _report_failure_detail(
        self, title: str, handling: str, detail: str
    ) -> None:
        """没有 OpResult 的分支：第三段换成原始详情文本。"""
        self.output_widget.append_text(title)
        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.log_handling_line", handling=handling)
        )
        if detail:
            self.output_widget.append_text(detail)

    def _report_busy_save(self) -> None:
        task_type = self._task_state.task_type or "unknown"
        self._report_failure_detail(
            i18n.t(f"{I18N_Prefix}.log_title_busy"),
            i18n.t(f"{I18N_Prefix}.log_handling_busy"),
            i18n.t(f"{I18N_Prefix}.log_detail_current_task", task=task_type),
        )

    # ── 加载 ─────────────────────────────────────────────────────
    def _load_settings_to_ui(self, initial: bool = False) -> None:
        settings: dict[str, Any] = {}

        for key in self._load_keys:
            result = SettingsManage.get(key)
            if result.is_ok:
                settings[key] = result.value
                continue

            settings[key] = getattr(S_Defs, key).default
            self._report_failure(
                i18n.t(
                    f"{I18N_Prefix}.log_title_read_failed",
                    item=self._item_labels.get(key, key),
                ),
                i18n.t(f"{I18N_Prefix}.log_handling_read_reset_default"),
                result,
            )

        self._applying = True
        try:
            backend = settings[S_Defs.model_backend.key]
            device = settings[S_Defs.inference_device.key]
            self._persisted_backend = (
                str(backend).strip() if isinstance(backend, str) and backend else None
            )
            self._persisted_device = (
                str(device).strip()
                if self._persisted_backend and isinstance(device, str) and device
                else None
            )
            self._persisted_device_half = (
                bool(settings[S_Defs.inference_device_half.key])
                if self._persisted_device
                else False
            )
            self._saved_values = dict(settings)

            self._set_combo_value(
                self.model_backend_combo_box, self._persisted_backend
            )
            ffmpeg_value = settings[S_Defs.ffmpeg_hw_encoder.key]
            self._set_combo_value(
                self.ffmpeg_hw_encoder_combo_box,
                str(ffmpeg_value) if ffmpeg_value else None,
            )
            self._set_combo_data_value(
                self.language_combo_box, settings[S_Defs.language.key]
            )
            self.check_update_checkbox.setChecked(
                bool(settings[S_Defs.check_update.key])
            )
            self.ui_scale_slider.setValue(int(settings[S_Defs.main_app_ui_scale.key]))
            self.remember_window_state_checkbox.setChecked(
                bool(settings[S_Defs.main_app_remember_window_state.key])
            )

            self._reset_inference_panel()
            self._set_ffmpeg_status(FfmpegDetectStatus.IDLE)
        finally:
            self._applying = False

        if initial:
            self._capture_runtime_baseline()
        self._update_restart_hints()
        self._sync_ui_state()

    def _default_inference_hint(self) -> InferenceHintStatus:
        backend = self._current_backend()
        if backend is None:
            return InferenceHintStatus.NEED_SELECT_BACKEND
        return InferenceHintStatus.HIDDEN

    def _should_show_need_check(self) -> bool:
        backend = self._current_backend()
        if backend is None:
            return False
        return not (
            backend == self._persisted_backend
            and self._persisted_device is not None
        )

    def _inference_hint_for_selection(self) -> InferenceHintStatus:
        if self._current_backend() is None:
            return InferenceHintStatus.NEED_SELECT_BACKEND
        if self._should_show_need_check():
            return InferenceHintStatus.NEED_CHECK
        return InferenceHintStatus.HIDDEN

    def _reset_inference_panel(self) -> None:
        self._last_checked_backend = None
        self._cached_device_items = []
        self._model_view = None
        self._model_status = None

        self.inference_device_combo_box.blockSignals(True)
        self.inference_device_combo_box.clear()
        self.inference_device_combo_box.blockSignals(False)
        self.inference_device_row.setVisible(False)

        self._set_environment_status(None)
        self._set_model_status(None)
        self._set_inference_hint(self._default_inference_hint())

    def _capture_runtime_baseline(self) -> None:
        # 语言以当前实际生效的 locale 为准；读取失败时 saved 只是默认值
        runtime_language = i18n.get("locale") or self._saved_values.get(
            S_Defs.language.key
        )
        self._runtime_baseline = {
            S_Defs.language.key: runtime_language,
            S_Defs.main_app_ui_scale.key: self._saved_values.get(
                S_Defs.main_app_ui_scale.key,
                S_Defs.main_app_ui_scale.default,
            ),
        }

    def _update_restart_hints(self) -> None:
        for key, label in self._restart_hint_labels.items():
            saved = self._saved_values.get(key)
            baseline = self._runtime_baseline.get(key)
            label.setVisible(key in self._restart_hint_armed and saved != baseline)

    def _on_item_saved(self, key: str) -> None:
        if key in self._restart_hint_labels:
            self._restart_hint_armed.add(key)
            self._update_restart_hints()

    # ── 即时保存 ─────────────────────────────────────────────────
    def _save_item(self, key: str, value) -> bool:
        """定向更新单个配置项；成功静默，失败回滚控件并打印三段。"""
        if self._applying:
            return False
        if self._task_state.is_busy:
            self._report_busy_save()
            return False
        if key in self._saved_values and self._saved_values[key] == value:
            return True

        result = SettingsManage.set(key, value)
        if not result.is_ok:
            self._report_failure(
                i18n.t(
                    f"{I18N_Prefix}.log_title_save_failed",
                    item=self._item_labels.get(key, key),
                ),
                i18n.t(f"{I18N_Prefix}.log_handling_save_rolled_back"),
                result,
            )
            self._revert_control(key)
            return False

        if result.value is not None:
            self._saved_values[key] = getattr(result.value, key)
        self._on_item_saved(key)
        return True

    def _revert_control(self, key: str) -> None:
        if key not in self._saved_values:
            return

        value = self._saved_values[key]
        self._applying = True
        try:
            if key == S_Defs.language.key:
                self._set_combo_data_value(self.language_combo_box, str(value))
            elif key == S_Defs.check_update.key:
                self.check_update_checkbox.setChecked(bool(value))
            elif key == S_Defs.main_app_ui_scale.key:
                self.ui_scale_slider.setValue(int(value))
            elif key == S_Defs.main_app_remember_window_state.key:
                self.remember_window_state_checkbox.setChecked(bool(value))
            elif key == S_Defs.ffmpeg_hw_encoder.key:
                self._set_combo_value(self.ffmpeg_hw_encoder_combo_box, str(value))
        finally:
            self._applying = False

    def _on_language_changed(self, _index: int) -> None:
        language_value = self.language_combo_box.currentData()
        if language_value is None:
            return
        self._save_item(S_Defs.language.key, str(language_value))

    def _on_check_update_toggled(self, checked: bool) -> None:
        self._save_item(S_Defs.check_update.key, bool(checked))

    def _on_remember_window_state_toggled(self, checked: bool) -> None:
        self._save_item(S_Defs.main_app_remember_window_state.key, bool(checked))

    def _on_ui_scale_committed(self, value: int) -> None:
        self._save_item(S_Defs.main_app_ui_scale.key, int(value))

    # ── FFmpeg ───────────────────────────────────────────────────
    def _set_ffmpeg_status(
        self, status: FfmpegDetectStatus, encoder: str | None = None
    ) -> None:
        self._ffmpeg_detect_status = status
        if status.text_key is None:
            self.ffmpeg_detect_status_label.setVisible(False)
            return
        self.ffmpeg_detect_status_label.setText(
            ffmpeg_status_text(status, encoder)
        )
        self.ffmpeg_detect_status_label.setStyleSheet(
            f"color: {UI_Style.COLORS[status.level]}; font-size: 12px;"
        )
        self.ffmpeg_detect_status_label.setVisible(True)

    def _on_ffmpeg_encoder_changed(self, _index: int) -> None:
        self._set_ffmpeg_status(FfmpegDetectStatus.IDLE)
        if self._applying:
            return
        value = self.ffmpeg_hw_encoder_combo_box.currentText().strip()
        if value:
            self._save_item(S_Defs.ffmpeg_hw_encoder.key, value)

    def _refresh_check_ffmpeg_encoder_ui(self, encoder_value: str | None) -> None:
        options = [str(item) for item in S_Defs.ffmpeg_hw_encoder.constraints["options"]]
        current_value = self.ffmpeg_hw_encoder_combo_box.currentText().strip()

        self.ffmpeg_hw_encoder_combo_box.blockSignals(True)
        self.ffmpeg_hw_encoder_combo_box.clear()
        self.ffmpeg_hw_encoder_combo_box.addItems(options)

        if encoder_value is not None:
            self._set_combo_value(self.ffmpeg_hw_encoder_combo_box, encoder_value)
        elif current_value:
            self._set_combo_value(self.ffmpeg_hw_encoder_combo_box, current_value)

        if self.ffmpeg_hw_encoder_combo_box.currentIndex() < 0 and options:
            self.ffmpeg_hw_encoder_combo_box.setCurrentIndex(0)
        self.ffmpeg_hw_encoder_combo_box.blockSignals(False)

    def on_check_ffmpeg_encoder_clicked(self) -> None:
        self._set_ffmpeg_status(FfmpegDetectStatus.DETECTING)
        cmd = build_cmd_head_python_exe(PathManage.CHECK_FFMPEG_ENCODER_WORKER_PATH)
        if not self._request_worker(
            cmd,
            "check_ffmpeg_encoder",
            backend=None,
            action_name=i18n.t(f"{I18N_Prefix}.ui_auto_detect_hw_button"),
        ):
            self._set_ffmpeg_status(FfmpegDetectStatus.FAILED)

    # ── 任务启动 / 抢占 ──────────────────────────────────────────
    def _request_worker(
        self,
        cmd: list[str],
        worker_type: str,
        backend: str | None,
        action_name: str,
    ) -> bool:
        if self._task_state.is_busy:
            self._pending_worker = _PendingWorker(
                cmd=cmd,
                worker_type=worker_type,
                backend=backend,
                action_name=action_name,
            )
            runner_id = self._task_state.runner_id
            if not runner_id:
                self._pending_worker = None
                return False
            result = process_manager_api.cancel(runner_id)
            if not result.is_ok:
                self._pending_worker = None
                self._report_failure(
                    i18n.t(f"{I18N_Prefix}.log_title_cancel_failed"),
                    i18n.t(f"{I18N_Prefix}.log_handling_cancel_failed"),
                    result,
                )
                return False
            self._preempting_runner_id = runner_id
            self.output_widget.append_text(
                i18n.t(
                    f"{I18N_Prefix}.log_info_preempt_requested", action=action_name
                )
            )
            return True
        return self._start_worker_now(cmd, worker_type, backend, action_name)

    def _start_worker_now(
        self,
        cmd: list[str],
        worker_type: str,
        backend: str | None,
        action_name: str,
    ) -> bool:
        result = process_manager_api.start(
            cmd, need_result=worker_type in _RESULT_WORKER_TYPES
        )
        if not result.is_ok:
            self._on_worker_start_failed(worker_type)
            self._report_failure(
                i18n.t(
                    f"{I18N_Prefix}.log_title_action_start_failed",
                    action=action_name,
                ),
                i18n.t(f"{I18N_Prefix}.log_handling_action_start_failed"),
                result,
            )
            self._sync_ui_state()
            return False

        runner_id = result.value
        self._task_state = _SettingsTaskState(
            task_type=worker_type, runner_id=runner_id, backend=backend
        )
        self.output_widget.bind_current_runner_id(runner_id)
        self._sync_ui_state()
        return True

    def _on_worker_start_failed(self, worker_type: str) -> None:
        if worker_type == "check":
            self.inference_device_row.setVisible(False)
            self._set_environment_status(None)
            self._set_model_status(None)
            self._set_inference_hint(self._default_inference_hint())
        elif worker_type == "check_ffmpeg_encoder":
            self._set_ffmpeg_status(FfmpegDetectStatus.FAILED)
        elif worker_type == "convert":
            self._refresh_model_state()

    def _on_runner_ended(self, runner_id: str, ended) -> None:
        if self._preempting_runner_id == runner_id:
            old_task_type = self._task_state.task_type
            self._preempting_runner_id = None
            self._task_state = _SettingsTaskState()
            self.output_widget.append_text(i18n.t(f"{I18N_Prefix}.log_info_preempted"))
            pending = self._pending_worker
            self._pending_worker = None

            # 旧任务的“进行中”状态不能留给新任务，否则会卡在 正在检查/检测中
            if old_task_type == "check":
                self.inference_device_row.setVisible(False)
                self._set_environment_status(None)
                self._set_model_status(None)
                self._set_inference_hint(self._default_inference_hint())
            elif old_task_type == "check_ffmpeg_encoder":
                self._set_ffmpeg_status(FfmpegDetectStatus.IDLE)
            self._sync_ui_state()

            if pending is not None:
                if pending.worker_type == "check":
                    self._set_inference_hint(InferenceHintStatus.CHECKING)
                elif pending.worker_type == "check_ffmpeg_encoder":
                    self._set_ffmpeg_status(FfmpegDetectStatus.DETECTING)
                self._start_worker_now(
                    pending.cmd,
                    pending.worker_type,
                    pending.backend,
                    pending.action_name,
                )
            return

        if self._task_state.runner_id != runner_id:
            return

        task_state = self._task_state
        self._task_state = _SettingsTaskState()
        self._sync_ui_state()

        if task_state.task_type == "check":
            self._handle_check_runner_ended(task_state.backend, ended)
        elif task_state.task_type == "convert":
            self._handle_convert_runner_ended(task_state.backend, ended)
        elif task_state.task_type == "check_ffmpeg_encoder":
            self._handle_check_ffmpeg_encoder_runner_ended(ended)

    def _cancel_model_task(self, task_type: str) -> None:
        if self._task_state.task_type != task_type:
            return
        runner_id = self._task_state.runner_id
        if not runner_id:
            return
        result = process_manager_api.cancel(runner_id)
        if not result.is_ok:
            self._report_failure(
                i18n.t(f"{I18N_Prefix}.log_title_cancel_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_cancel_failed"),
                result,
            )
            return
        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_cancel_requested")
        )

    def on_cancel_check_model_button_clicked(self) -> None:
        self._cancel_model_task("check")

    def on_cancel_convert_model_button_clicked(self) -> None:
        self._cancel_model_task("convert")

    # ── 推理状态枚举显示 ─────────────────────────────────────────
    def _set_inference_hint(self, status: InferenceHintStatus) -> None:
        if status.text_key is None:
            self.inference_hint_label.setVisible(False)
            return
        self.inference_hint_label.setText(status_text(status))
        self.inference_hint_label.setStyleSheet(
            f"color: {UI_Style.COLORS['warning']}; font-size: 12px;"
        )
        self.inference_hint_label.setVisible(True)

    def _set_environment_status(
        self,
        status: EnvironmentStatus | None,
        *,
        offer_install: bool = False,
    ) -> None:
        if status is None:
            self.environment_status_label.setVisible(False)
            self.open_install_script_button.setVisible(False)
            return
        self.environment_status_label.set_status(status_text(status), status.level)
        self.environment_status_label.setVisible(True)
        self.open_install_script_button.setVisible(offer_install)

    def _set_model_status(self, status: ModelStatus | None) -> None:
        self._model_status = status
        if status is None:
            self.model_status_label.setVisible(False)
            return
        self.model_status_label.set_status(status_text(status), status.level)
        self.model_status_label.setVisible(True)

    # ── 推理草稿 / 已保存 ────────────────────────────────────────
    def _current_backend(self) -> str | None:
        text = self.model_backend_combo_box.currentText().strip()
        return text or None

    def _current_device_item(self) -> InferenceDeviceItem | None:
        if AppInfoManage.is_lite():
            return None
        if self.inference_device_row.isHidden():
            return None
        data = self.inference_device_combo_box.currentData()
        return data if isinstance(data, InferenceDeviceItem) else None

    def _persisted_triple(self) -> tuple[str | None, str | None, bool | None]:
        device = self._persisted_device
        half = self._persisted_device_half if device else None
        return self._persisted_backend, device, half

    def _draft_triple(self) -> tuple[str | None, str | None, bool | None]:
        backend = self._current_backend()
        device_item = self._current_device_item()
        if device_item is not None and device_item.device_id:
            return backend, device_item.device_id, device_item.half_supported
        # 设备行还没显示时，草稿沿用已保存设备（仅当后端没变）
        if backend is not None and backend == self._persisted_backend:
            device = self._persisted_device
            half = self._persisted_device_half if device else None
            return backend, device, half
        return backend, None, None

    # ── 推理交互 ─────────────────────────────────────────────────
    def _on_backend_changed(self, _text: str) -> None:
        if self._applying:
            return
        self._last_checked_backend = None
        self._cached_device_items = []
        self._model_view = None
        self._model_status = None

        self.inference_device_row.setVisible(False)
        self.inference_device_combo_box.blockSignals(True)
        self.inference_device_combo_box.clear()
        self.inference_device_combo_box.blockSignals(False)

        self._set_environment_status(None)
        self._set_model_status(None)
        self._set_inference_hint(self._inference_hint_for_selection())
        self._sync_ui_state()

    def _on_inference_device_changed(self, _index: int) -> None:
        if self._applying:
            return
        self._set_inference_hint(InferenceHintStatus.HIDDEN)
        self._refresh_model_state()
        self._apply_inference_if_ready()

    def _populate_inference_device_combo(
        self, items: list[InferenceDeviceItem]
    ) -> None:
        self.inference_device_combo_box.blockSignals(True)
        self.inference_device_combo_box.clear()
        for item in items:
            half_text = "FP16" if item.half_supported else "FP32"
            if item.device_id and item.name:
                item_text = f"[{item.device_id}] {item.name} ({half_text})"
            elif item.device_id:
                item_text = f"[{item.device_id}] ({half_text})"
            else:
                item_text = "—"
            self.inference_device_combo_box.addItem(item_text, item)

        target_index = -1
        if self._persisted_device:
            for i in range(self.inference_device_combo_box.count()):
                data = self.inference_device_combo_box.itemData(i)
                if (
                    isinstance(data, InferenceDeviceItem)
                    and data.device_id == self._persisted_device
                ):
                    target_index = i
                    break
        if target_index < 0 and self.inference_device_combo_box.count() > 0:
            target_index = 0
        if target_index >= 0:
            self.inference_device_combo_box.setCurrentIndex(target_index)

        self.inference_device_combo_box.blockSignals(False)
        self.inference_device_label.setVisible(True)
        self.inference_device_combo_box.setVisible(True)
        self.inference_device_row.setVisible(True)

    def _refresh_inference_device_ui_after_check(self, backend: str, ended) -> bool:
        worker_result = getattr(ended, "result", None)
        worker_value = (
            worker_result.value
            if worker_result is not None and worker_result.is_ok
            else None
        )
        items = device_items_from_worker_value(worker_value, backend)
        self._cached_device_items = items
        self._last_checked_backend = backend
        if not items:
            self.inference_device_row.setVisible(False)
            return False
        self._populate_inference_device_combo(items)
        return True

    def _refresh_model_state(self) -> None:
        backend = self._current_backend()
        device_item = self._current_device_item()
        if backend is None or device_item is None or not device_item.device_id:
            self._model_view = None
            self._set_model_status(None)
            self._sync_ui_state()
            return

        view = inspect_model(backend, device_item.half_supported)
        if view is None:
            self._model_view = None
            self._set_model_status(None)
            self._sync_ui_state()
            return

        self._model_view = view
        if view.status_text == "compatible":
            self._set_model_status(ModelStatus.AVAILABLE)
        elif view.status_text == "not_converted":
            self._set_model_status(ModelStatus.NEEDS_CONVERT)
        else:
            self._set_model_status(ModelStatus.UNAVAILABLE)
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_model_check_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_model_check_failed"),
                view.detail or "",
            )
        self._sync_ui_state()

    def _apply_inference_if_ready(self) -> bool:
        if self._applying or self._task_state.is_busy:
            return False

        backend, device, device_half = self._draft_triple()
        if backend is None or device is None or device_half is None:
            return False
        if self._last_checked_backend != backend:
            return False
        if not any(item.device_id == device for item in self._cached_device_items):
            return False
        view = inspect_model(backend, device_half)
        if view is None or not view.is_usable:
            return False
        if (backend, device, device_half) == self._persisted_triple():
            return False

        result = SettingsManage.set_many(
            {
                S_Defs.model_backend.key: backend,
                S_Defs.inference_device.key: device,
                S_Defs.inference_device_half.key: device_half,
            }
        )
        if not result.is_ok:
            self._set_inference_hint(InferenceHintStatus.NOT_APPLIED)
            self._report_failure(
                i18n.t(f"{I18N_Prefix}.log_title_inference_save_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_inference_save_kept"),
                result,
            )
            return False

        config = result.value
        if config is not None:
            self._persisted_backend = (
                str(config.model_backend).strip() if config.model_backend else None
            )
            self._persisted_device = (
                str(config.inference_device).strip()
                if config.inference_device
                else None
            )
            self._persisted_device_half = (
                bool(config.inference_device_half)
                if self._persisted_device
                else False
            )
        self._set_inference_hint(InferenceHintStatus.HIDDEN)
        return True

    # ── 检查 / 转换 ──────────────────────────────────────────────
    def on_check_model_clicked(self) -> None:
        backend = self._current_backend()
        if backend is None:
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_check_unavailable"),
                i18n.t(f"{I18N_Prefix}.log_handling_action_start_failed"),
                i18n.t(f"{I18N_Prefix}.log_detail_no_backend"),
            )
            self._set_inference_hint(InferenceHintStatus.NEED_SELECT_BACKEND)
            return

        backend_id = ModelInferenceManage.get_model_backend_id(backend)
        if backend_id is None:
            self._set_environment_status(
                EnvironmentStatus.UNAVAILABLE, offer_install=True
            )
            self._set_inference_hint(InferenceHintStatus.HIDDEN)
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_check_unavailable"),
                i18n.t(f"{I18N_Prefix}.log_handling_check_failed"),
                i18n.t(f"{I18N_Prefix}.log_detail_error", error=backend),
            )
            return

        self._model_view = None
        self._model_status = None
        self._last_checked_backend = None
        self._cached_device_items = []
        self.inference_device_row.setVisible(False)
        self._set_environment_status(None)
        self._set_model_status(None)
        self._set_inference_hint(InferenceHintStatus.CHECKING)
        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_check_start", backend=backend)
        )

        cmd = build_cmd_head_python_exe(PathManage.CHECK_DEVICE_WORKER_PATH)
        cmd.append(backend_id)
        if not self._request_worker(
            cmd,
            "check",
            backend=backend,
            action_name=i18n.t(f"{I18N_Prefix}.ui_check_model_button"),
        ):
            self._set_inference_hint(self._default_inference_hint())

    def _handle_check_runner_ended(self, backend: str | None, ended) -> None:
        if backend is not None and self._current_backend() not in (None, backend):
            self.output_widget.append_text(i18n.t(f"{I18N_Prefix}.log_info_preempted"))
            return

        if getattr(ended, "cancelled", False):
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.notice_check_cancelled", backend=backend or "")
            )
            self.inference_device_row.setVisible(False)
            self._set_environment_status(None)
            self._set_model_status(None)
            self._set_inference_hint(self._inference_hint_for_selection())
            self._sync_ui_state()
            return

        crashed = bool(getattr(ended, "crashed", False))
        exit_code = getattr(ended, "exit_code", None)
        failed = crashed or exit_code is None or exit_code != 0

        if failed:
            if crashed or exit_code is None:
                self._set_environment_status(EnvironmentStatus.UNAVAILABLE)
            else:
                self._set_environment_status(
                    EnvironmentStatus.UNAVAILABLE, offer_install=True
                )
            self.inference_device_row.setVisible(False)
            self._set_model_status(None)
            self._set_inference_hint(InferenceHintStatus.HIDDEN)
            self._report_check_failure(backend, ended)
            self._sync_ui_state()
            return

        worker_result = getattr(ended, "result", None)
        if worker_result is None or not worker_result.is_ok:
            # 退出码是 0 但结果文件缺失/损坏：检查结论不可用，按失败处理
            self._set_environment_status(EnvironmentStatus.UNAVAILABLE)
            self.inference_device_row.setVisible(False)
            self._set_model_status(None)
            self._set_inference_hint(InferenceHintStatus.HIDDEN)
            self._report_check_failure(backend, ended)
            self._sync_ui_state()
            return

        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_check_pass", backend=backend or "")
        )
        if not self._refresh_inference_device_ui_after_check(backend or "", ended):
            self._set_environment_status(EnvironmentStatus.UNAVAILABLE)
            self._set_model_status(None)
            self._set_inference_hint(InferenceHintStatus.HIDDEN)
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.log_info_no_devices")
            )
            self._sync_ui_state()
            return

        self._set_environment_status(EnvironmentStatus.AVAILABLE)
        self._set_inference_hint(InferenceHintStatus.HIDDEN)
        self._refresh_model_state()
        self._apply_inference_if_ready()

    def _report_check_failure(self, backend: str | None, ended) -> None:
        details: list[str] = []
        if bool(getattr(ended, "crashed", False)):
            details.append(i18n.t(f"{I18N_Prefix}.log_detail_crashed"))
        exit_code = getattr(ended, "exit_code", None)
        if exit_code is not None:
            details.append(
                i18n.t(f"{I18N_Prefix}.log_detail_exit_code", code=exit_code)
            )
        error_msg = getattr(ended, "error_msg", None)
        if error_msg:
            details.append(
                i18n.t(f"{I18N_Prefix}.log_detail_error", error=error_msg)
            )
        worker_result = getattr(ended, "result", None)
        if worker_result is None:
            details.append(
                i18n.t(f"{I18N_Prefix}.log_detail_worker_result_missing")
            )
        elif not worker_result.is_ok:
            details.append(
                i18n.t(
                    f"{I18N_Prefix}.log_detail_error",
                    error=worker_result.error_msg or worker_result.source,
                )
            )
        title = i18n.t(
            f"{I18N_Prefix}.log_title_check_failed", backend=backend or ""
        )
        handling = i18n.t(f"{I18N_Prefix}.log_handling_check_failed")
        if details:
            self._report_failure_detail(title, handling, "\n".join(details))
        else:
            self._report_failure_detail(title, handling, "")

    def on_convert_model_clicked(self) -> None:
        backend = self._current_backend()
        device_item = self._current_device_item()
        if backend is None or device_item is None:
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_convert_unavailable"),
                i18n.t(f"{I18N_Prefix}.log_handling_convert_no_target"),
                i18n.t(
                    f"{I18N_Prefix}.log_detail_no_backend"
                    if backend is None
                    else f"{I18N_Prefix}.log_detail_no_device"
                ),
            )
            return

        backend_id = ModelInferenceManage.get_model_backend_id(backend)
        if backend_id is None:
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_convert_unavailable"),
                i18n.t(f"{I18N_Prefix}.log_handling_convert_no_target"),
                i18n.t(f"{I18N_Prefix}.log_detail_error", error=backend),
            )
            return

        batch_specs = (
            S_Defs.predict_batch_size_detect_obb,
            S_Defs.predict_batch_size_classify,
            S_Defs.predict_batch_size_touch_hold,
        )
        batch_values: list[Any] = []
        for definition in batch_specs:
            result = SettingsManage.get(definition.key)
            if not result.is_ok:
                self._report_failure(
                    i18n.t(f"{I18N_Prefix}.log_title_convert_unavailable"),
                    i18n.t(f"{I18N_Prefix}.log_handling_convert_read_failed"),
                    result,
                )
                return
            batch_values.append(result.value)

        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_convert_start", backend=backend)
        )

        cmd = build_cmd_head_python_exe(PathManage.MODEL_CONVERT_WORKER_PATH)
        cmd.extend(
            [
                backend_id,
                str(batch_values[0]),
                str(batch_values[1]),
                str(batch_values[2]),
                "true" if device_item.half_supported else "false",
            ]
        )
        self._request_worker(
            cmd,
            "convert",
            backend=backend,
            action_name=i18n.t(f"{I18N_Prefix}.ui_convert_model_button"),
        )
    def _handle_convert_runner_ended(self, backend: str | None, ended) -> None:
        if getattr(ended, "cancelled", False):
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.notice_convert_cancelled", backend=backend or "")
            )
            self._refresh_model_state()
            self._sync_ui_state()
            return

        crashed = bool(getattr(ended, "crashed", False))
        exit_code = getattr(ended, "exit_code", None)
        failed = crashed or exit_code is None or exit_code != 0
        if failed:
            details: list[str] = []
            if crashed:
                details.append(i18n.t(f"{I18N_Prefix}.log_detail_crashed"))
            if exit_code is not None:
                details.append(
                    i18n.t(f"{I18N_Prefix}.log_detail_exit_code", code=exit_code)
                )
            error_msg = getattr(ended, "error_msg", None)
            if error_msg:
                details.append(
                    i18n.t(f"{I18N_Prefix}.log_detail_error", error=error_msg)
                )
            self._report_failure_detail(
                i18n.t(
                    f"{I18N_Prefix}.log_title_convert_failed",
                    backend=backend or "",
                ),
                i18n.t(f"{I18N_Prefix}.log_handling_convert_failed"),
                "\n".join(details),
            )
            self._refresh_model_state()
            self._sync_ui_state()
            return

        device_item = self._current_device_item()
        if device_item is None:
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_convert_failed", backend=backend or ""),
                i18n.t(f"{I18N_Prefix}.log_handling_convert_failed"),
                i18n.t(f"{I18N_Prefix}.log_detail_no_device"),
            )
            self._refresh_model_state()
            self._sync_ui_state()
            return

        path_result = PathManage.resolve_model_paths(
            backend or "", device_item.half_supported
        )
        if not path_result.is_ok:
            self._report_failure(
                i18n.t(f"{I18N_Prefix}.log_title_convert_failed", backend=backend or ""),
                i18n.t(f"{I18N_Prefix}.log_handling_convert_failed")
                + "\n"
                + i18n.t(f"{I18N_Prefix}.notice_model_missing_instruction"),
                path_result,
            )
            self._refresh_model_state()
            self._sync_ui_state()
            return

        self.output_widget.append_text(
            i18n.t(f"{I18N_Prefix}.notice_convert_success", backend=backend or "")
        )
        self._refresh_model_state()
        self._apply_inference_if_ready()

    def _handle_check_ffmpeg_encoder_runner_ended(self, ended) -> None:
        if getattr(ended, "cancelled", False):
            self._set_ffmpeg_status(FfmpegDetectStatus.IDLE)
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.log_info_ffmpeg_cancelled")
            )
            return

        crashed = bool(getattr(ended, "crashed", False))
        exit_code = getattr(ended, "exit_code", None)
        if crashed or exit_code is None or exit_code != 0:
            details: list[str] = []
            if crashed:
                details.append(i18n.t(f"{I18N_Prefix}.log_detail_crashed"))
            if exit_code is not None:
                details.append(
                    i18n.t(f"{I18N_Prefix}.log_detail_exit_code", code=exit_code)
                )
            error_msg = getattr(ended, "error_msg", None)
            if error_msg:
                details.append(
                    i18n.t(f"{I18N_Prefix}.log_detail_error", error=error_msg)
                )
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.ui_ffmpeg_detect_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_action_start_failed"),
                "\n".join(details),
            )
            self._set_ffmpeg_status(FfmpegDetectStatus.FAILED)
            return

        worker_result = getattr(ended, "result", None)
        if worker_result is None or not worker_result.is_ok:
            details: list[str] = []
            if worker_result is None:
                details.append(
                    i18n.t(f"{I18N_Prefix}.log_detail_worker_result_missing")
                )
            else:
                details.append(
                    i18n.t(
                        f"{I18N_Prefix}.log_detail_error",
                        error=worker_result.error_msg or worker_result.source,
                    )
                )
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.ui_ffmpeg_detect_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_action_start_failed"),
                "\n".join(details),
            )
            self._set_ffmpeg_status(FfmpegDetectStatus.FAILED)
            return

        encoder_value = worker_result.value
        if isinstance(encoder_value, str):
            encoder_value = encoder_value.strip() or None
        else:
            encoder_value = None

        self._refresh_check_ffmpeg_encoder_ui(encoder_value)
        if encoder_value:
            saved = self._save_item(
                S_Defs.ffmpeg_hw_encoder.key, encoder_value
            )
            if saved:
                self._set_ffmpeg_status(
                    FfmpegDetectStatus.APPLIED, encoder_value
                )
            else:
                self._set_ffmpeg_status(
                    FfmpegDetectStatus.NOT_APPLIED, encoder_value
                )
        else:
            self._set_ffmpeg_status(FfmpegDetectStatus.NO_ENCODER)
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.log_info_ffmpeg_no_encoder")
            )

    # ── 恢复默认 / 窗口 / 安装脚本 / 更新检查 ────────────────────
    def on_reset_clicked(self) -> None:
        confirmed = show_confirm_dialog(
            i18n.t(f"{I18N_Prefix}.ui_reset_confirm_title"),
            i18n.t(f"{I18N_Prefix}.ui_reset_confirm_text"),
        )
        self.window().raise_()
        self.window().activateWindow()
        if not confirmed:
            return

        self.reset_button.setEnabled(False)
        try:
            result = SettingsManage.reset()
            if not result.is_ok:
                self._report_failure(
                    i18n.t(f"{I18N_Prefix}.log_title_reset_failed"),
                    i18n.t(f"{I18N_Prefix}.log_handling_reset_unchanged"),
                    result,
                )
                return

            self.output_widget.append_text(
                f"[{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}] "
                + i18n.t(f"{I18N_Prefix}.notice_reset_success")
            )
            self._restart_hint_armed.update(self._restart_hint_labels.keys())
            self._load_settings_to_ui(initial=False)
        finally:
            self._sync_ui_state()

    def _on_reset_window_state_clicked(self) -> None:
        result = self.window().reset_window_to_default()
        if result.is_ok:
            self.output_widget.append_text(
                i18n.t(f"{I18N_Prefix}.log_window_state_reset")
            )
            return
        self._report_failure(
            i18n.t(f"{I18N_Prefix}.log_title_reset_window_failed"),
            i18n.t(f"{I18N_Prefix}.log_handling_reset_window_failed"),
            result,
        )

    def _on_open_install_script_clicked(self) -> None:
        install_bat = PathManage.INSTALL_BAT_PATH
        if not install_bat.is_file():
            self._report_failure_detail(
                i18n.t(f"{I18N_Prefix}.log_title_install_missing"),
                i18n.t(f"{I18N_Prefix}.log_handling_install_missing"),
                str(install_bat),
            )
            return

        try:
            self.open_install_script_button.setEnabled(False)
            confirmed = show_confirm_dialog(
                i18n.t(f"{I18N_Prefix}.ui_open_install_script_confirm_title"),
                i18n.t(f"{I18N_Prefix}.ui_open_install_script_confirm_text"),
            )
        finally:
            self.open_install_script_button.setEnabled(True)

        if not confirmed:
            return

        result = launch_install_script(install_bat, InstallAction.REINSTALL_BACKEND)
        if not result.is_ok:
            self._report_failure(
                i18n.t(f"{I18N_Prefix}.log_title_install_launch_failed"),
                i18n.t(f"{I18N_Prefix}.log_handling_install_launch_failed"),
                result,
            )
            return

        self.window().close()

    def _on_check_update_now_clicked(self) -> None:
        self._update_check_in_progress = True
        self.check_update_now_button.setEnabled(False)

        def _on_finished() -> None:
            self._update_check_in_progress = False
            self._sync_ui_state()

        check_update(force=True, on_finished=_on_finished)

    # ── 可用状态 ─────────────────────────────────────────────────
    def _sync_ui_state(self) -> None:
        is_busy = self._task_state.is_busy

        widgets = (
            self.model_backend_combo_box,
            self.check_model_button,
            self.open_install_script_button,
            self.inference_device_combo_box,
            self.ffmpeg_hw_encoder_combo_box,
            self.check_ffmpeg_encoder_button,
            self.check_update_checkbox,
            self.check_update_now_button,
            self.language_combo_box,
            self.ui_scale_slider,
            self.remember_window_state_checkbox,
            self.reset_window_state_button,
            self.reset_button,
        )
        for widget in widgets:
            widget.setEnabled(not is_busy)

        self.check_model_button.setEnabled(
            not is_busy and self._current_backend() is not None
        )
        self.check_update_now_button.setEnabled(
            not is_busy and not self._update_check_in_progress
        )
        self.convert_model_button.setEnabled(not is_busy)
        self.convert_model_button.setVisible(
            bool(
                self._model_view
                and self._model_status is ModelStatus.NEEDS_CONVERT
                and not is_busy
            )
        )
        self.cancel_check_model_button.setVisible(self._task_state.can_cancel_check)
        self.cancel_check_model_button.setEnabled(self._task_state.can_cancel_check)
        self.cancel_convert_model_button.setVisible(
            self._task_state.can_cancel_convert
        )
        self.cancel_convert_model_button.setEnabled(
            self._task_state.can_cancel_convert
        )
