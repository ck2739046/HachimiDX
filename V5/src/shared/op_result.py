import sys
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dc_field
from textwrap import indent
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class Issue:
    code: str
    field: str | None = None
    params: dict = dc_field(default_factory=dict)


@dataclass(frozen=True)
class OpResult(Generic[T]):
    is_ok: bool
    value: T | None = None
    error_msg: str = ""
    error_raw: object = None
    inner: "OpResult | None" = None
    issues: tuple[Issue, ...] = ()
    # 调用 ok() 或 err() 的位置，仅用于诊断，不参与结果比较
    source: str = dc_field(default="", compare=False)


def _get_caller_context() -> str:
    """只读取调用 ok() 或 err() 的那一帧，避免遍历整个调用栈。"""
    try:
        frame = sys._getframe(2)
    except (AttributeError, ValueError):
        return "unknown:unknown"
    return f"{frame.f_code.co_filename}, line {frame.f_lineno}, {frame.f_code.co_name}()"


def ok(value: T | None = None) -> OpResult[T]:
    return OpResult(True, value, source=_get_caller_context())


def err(
    error_msg: str, *, error_raw=None, inner=None, issues=(), code="", **params
) -> OpResult:
    if code:
        issues = (Issue(code, params=params), *issues)
    return OpResult(
        False,
        error_msg=error_msg,
        error_raw=error_raw,
        inner=inner,
        issues=tuple(issues),
        source=_get_caller_context(),
    )


def _format_failure(result: OpResult, tr: Callable[..., str | None] | None) -> str:
    lines = []
    needs_summary = not result.issues
    for issue in result.issues:
        try:
            text = tr(issue.code, **issue.params) if tr is not None else None
        except (LookupError, ValueError, TypeError) as exc:
            lines.append(f"[i18n] {exc!r}")
            text = None
        if text and text != issue.code:
            lines.append(text)
        else:
            needs_summary = True
            lines.append(repr(issue))

    if needs_summary and result.error_msg:
        lines.insert(0, result.error_msg)
    if result.error_raw is not None:
        lines.append(repr(result.error_raw))
    return "\n".join(lines)


def format_op_result(
    result: OpResult, *, tr: Callable[..., str | None] | None = None, prefix: str = ""
) -> str:
    """返回诊断文本，按 inner 从外到内排列，每层多缩进两个空格。

    调用方可传入 tr(code, **params)。没有译文时保留该层的 error_msg
    和未翻译的 Issue。每层末尾附上调用位置，原始错误和调用位置不参与翻译。
    """
    blocks = []
    current: OpResult | None = result
    while current is not None:
        if current.is_ok:
            text = "OK" if current.value is None else f"OK: {current.value!r}"
        else:
            text = _format_failure(current, tr)
        if current.source:
            source = f"source: {current.source}"
            text = f"{text}\n{source}" if text else source
        if text:
            blocks.append(indent(text, prefix))
        current = current.inner
        prefix += "  "
    return "\n".join(blocks)
