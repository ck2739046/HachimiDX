"""把 schema 里的固定 options 解析成可显示的 (label, value) 列表。"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class I18nLabel:
    """标记该 label 是需要通过 i18n key 解析的文案。"""

    key: str


class _OptionDefinition(Protocol):
    constraints: dict | None


def _resolve_label(label: Any, translate: Callable[[str], str] | None) -> str:
    if isinstance(label, I18nLabel):
        return str(translate(label.key)) if translate else label.key
    return str(label)


def _default_translate(key: str) -> str:
    import i18n

    return i18n.t(key)


def labeled_options(
    definition: _OptionDefinition,
    *,
    translate: Callable[[str], str] | None = _default_translate,
) -> list[tuple[str, Any]]:
    """返回 [(display_label, raw_value)]。

    约定 constraints 里：

    - ``options``: 原始值列表；
    - ``options_labels``: 可选，value -> label；
    - label 可以是固定字符串，也可以是 ``I18nLabel("完整 key")``。

    未提供 label 的值回退到 ``str(value)``。``I18nLabel`` 默认通过 i18n.t
    解析；测试或特殊页面可以传入自己的 ``translate``。固定文案和 i18n
    文案可以混在同一个 ``options_labels`` 里。
    """

    constraints = definition.constraints or {}
    options = constraints.get("options", ())
    labels = constraints.get("options_labels", {})

    result: list[tuple[str, Any]] = []
    for value in options:
        label = labels.get(value, value)
        result.append((_resolve_label(label, translate), value))
    return result
