"""设置页状态枚举。

把设置页里「环境可用性 / 模型可用性 / 推理提示 / FFmpeg 硬件检测」这几类短状态
各自收拢成一个枚举：每个成员携带 ``(i18n 文案键, 状态胶囊颜色语义)`` 二元组。

颜色语义由 ``level`` 属性给出，对应状态胶囊的 success / warning / error 三档：
  - success：可用 / 已应用（绿色胶囊）
  - warning：待转换、进行中（黄色胶囊）
  - error：不可用 / 检测失败（红色胶囊）

页面只负责把 ``level`` 传给状态胶囊、把 ``status_text(...)`` /
``ffmpeg_status_text(...)`` 的结果填进胶囊文字，不再各自维护
「状态 -> 文案 / 颜色」的映射。文案键统一拼接 ``app.settings_page.`` 前缀后
交给 i18n 翻译。

本模块刻意不依赖 Qt，方便界面层和纯逻辑层复用。
"""

from enum import Enum

import i18n

_I18N_PREFIX = "app.settings_page"


class EnvironmentStatus(Enum):
    """运行环境（Python / 依赖）状态，颜色对应胶囊的 success / error 档位。"""

    AVAILABLE = ("environment_status_available", "success")
    UNAVAILABLE = ("environment_status_unavailable", "error")

    @property
    def text_key(self) -> str | None:
        """i18n 文案键（不含 ``app.settings_page.`` 前缀）。"""
        return self.value[0]

    @property
    def level(self) -> str:
        """状态胶囊语义色：success / error。"""
        return self.value[1]


class ModelStatus(Enum):
    """模型文件状态，颜色对应胶囊的 success / warning / error 档位。"""

    AVAILABLE = ("model_status_available", "success")
    NEEDS_CONVERT = ("model_status_needs_convert", "warning")
    UNAVAILABLE = ("model_status_unavailable", "error")

    @property
    def text_key(self) -> str | None:
        """i18n 文案键（不含 ``app.settings_page.`` 前缀）。"""
        return self.value[0]

    @property
    def level(self) -> str:
        """状态胶囊语义色：success / warning / error。"""
        return self.value[1]


class InferenceHintStatus(Enum):
    """推理设置行下方的提示状态，全部为 warning 档提示色；HIDDEN 表示不显示。

    同一时间只显示一个状态，全部由同一个提示标签承载。
    """

    HIDDEN = (None, None)
    NEED_SELECT_BACKEND = ("ui_inference_hint_select_backend", "warning")
    NEED_CHECK = ("ui_inference_need_check", "warning")
    CHECKING = ("ui_inference_hint_checking", "warning")
    NOT_APPLIED = ("ui_inference_not_written", "warning")

    @property
    def text_key(self) -> str | None:
        """i18n 文案键；None 表示该状态不显示文字。"""
        return self.value[0]

    @property
    def level(self) -> str | None:
        """状态胶囊语义色：success / warning / error；None 表示不显示胶囊。"""
        return self.value[1]


class FfmpegDetectStatus(Enum):
    """FFmpeg 硬件编码器检测状态，颜色对应胶囊的 success / warning / error 档位。

    IDLE 表示尚未检测、不显示；APPLIED / NOT_APPLIED 的文案带 encoder 占位符，
    需用 ``ffmpeg_status_text`` 翻译。
    """

    IDLE = (None, None)
    DETECTING = ("ui_ffmpeg_detect_running", "warning")
    APPLIED = ("ui_ffmpeg_detect_applied", "success")
    NOT_APPLIED = ("ui_ffmpeg_detect_not_applied", "warning")
    NO_ENCODER = ("ui_ffmpeg_detect_no_result", "warning")
    FAILED = ("ui_ffmpeg_detect_failed", "error")

    @property
    def text_key(self) -> str | None:
        """i18n 文案键；None 表示该状态不显示文字。"""
        return self.value[0]

    @property
    def level(self) -> str | None:
        """状态胶囊语义色：success / warning / error；None 表示不显示胶囊。"""
        return self.value[1]


def status_text(
    status: EnvironmentStatus | ModelStatus | InferenceHintStatus | FfmpegDetectStatus,
) -> str:
    """通用状态文案。

    仅用于文案键不含占位符的状态；``FfmpegDetectStatus`` 的 APPLIED /
    NOT_APPLIED 需要 encoder 参数，请改用 :func:`ffmpeg_status_text`。
    """
    if status.text_key is None:
        return ""
    return i18n.t(f"{_I18N_PREFIX}.{status.text_key}")


def ffmpeg_status_text(status: FfmpegDetectStatus, encoder: str | None = None) -> str:
    """FFmpeg 检测状态文案。

    APPLIED / NOT_APPLIED 会把 ``encoder`` 填进文案占位符；encoder 为空时填空串。
    """
    if status.text_key is None:
        return ""
    return i18n.t(f"{_I18N_PREFIX}.{status.text_key}", encoder=encoder or "")
