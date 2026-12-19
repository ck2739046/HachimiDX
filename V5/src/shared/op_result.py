import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from dataclasses import field as dc_field
from textwrap import indent
from typing import Generic, TypeVar

T = TypeVar("T")
Translator = Callable[..., str | None]


@dataclass(frozen=True)
class Issue:
    # 错误码，一般是 i18n 对应文本的键名
    code: str
    # 出错的表单字段名，例如 end_sec。页面据此高亮输入控件。
    # 与具体字段无关的问题（如下载失败）保留 None。
    field: str | None = None
    # i18n 文本需要填入的具体值
    # 比如有个 issue 的文本是 "输入的值 {value} 不合法"
    # 那么 params 就可以是 {"value": "abc"}
    params: dict = dc_field(default_factory=dict)


@dataclass(frozen=True)
class OpResult(Generic[T]):
    # 是否成功
    is_ok: bool
    # 成功的返回值, 失败时为 None
    value: T | None = None
    # 错误提示
    error_msg: str = ""
    # 原始错误，比如 except 捕获的异常对象、命令和返回码
    error_raw: object = None
    # 下游操作的完整失败结果，便于从外层提示追到最初的错误
    inner: "OpResult | None" = None
    # 同一次操作可以有多条问题，例如表单的两个字段同时不合法
    issues: tuple[Issue, ...] = ()
    # 调用 ok() 或 err() 的位置，仅用于诊断，不参与结果比较
    source: str = dc_field(default="", compare=False)


def _get_caller_context() -> str:
    """只读取调用 ok() 或 err() 的那一帧，避免遍历整个调用栈。"""
    try:
        # 第 0 层是当前函数，第 1 层是 ok/err，第 2 层才是业务调用处。
        frame = sys._getframe(2)
    except (AttributeError, ValueError):
        return "unknown:unknown"
    filename = frame.f_code.co_filename
    function_name = frame.f_code.co_name
    return f"{filename}, line {frame.f_lineno}, {function_name}()"


def ok(value: T | None = None) -> OpResult[T]:
    return OpResult(is_ok=True, value=value, source=_get_caller_context())


def err(
    error_msg: str,
    *,
    error_raw: object = None,
    inner: OpResult | None = None,
    issues: Iterable[Issue] = (),
    code: str = "",
    **params: object,
) -> OpResult[None]:
    if code:
        new_issue = Issue(code=code, params=params)
        issues = (new_issue, *issues)

    return OpResult(
        is_ok=False,
        error_msg=error_msg,
        error_raw=error_raw,
        inner=inner,
        issues=tuple(issues),
        source=_get_caller_context(),
    )


def _format_failure(result: OpResult, tr: Translator | None) -> str:
    lines = []
    needs_summary = not result.issues
    for issue in result.issues:
        translated = None
        if tr is not None:
            try:
                translated = tr(issue.code, **issue.params)
            except (LookupError, ValueError, TypeError) as exc:
                # 一条译文的占位符有误时，仍要继续显示其余问题。
                lines.append(f"[i18n] {exc!r}")

        # 翻译函数找不到文本时可能原样返回消息码。
        if translated and translated != issue.code:
            lines.append(translated)
            continue

        needs_summary = True
        lines.append(repr(issue))

    if needs_summary and result.error_msg:
        lines.insert(0, result.error_msg)
    if result.error_raw is not None:
        lines.append(repr(result.error_raw))
    return "\n".join(lines)


def format_op_result(
    result: OpResult, *, tr: Translator | None = None, prefix: str = ""
) -> str:
    """返回诊断文本，按 inner 从外到内排列，每层多缩进两个空格。

    调用方可传入 tr(code, **params)。没有译文时保留该层的 error_msg
    和未翻译的 Issue。每层末尾附上调用位置，原始错误和调用位置不参与翻译。
    """
    blocks = []
    current: OpResult | None = result
    while current is not None:
        if not current.is_ok:
            text = _format_failure(current, tr)
        elif current.value is None:
            text = "OK"
        else:
            text = f"OK: {current.value!r}"

        # 这一层的正文和调用位置使用相同的缩进。
        if text:
            blocks.append(indent(text, prefix))
        if current.source:
            blocks.append(indent(f"source: {current.source}", prefix))

        current = current.inner
        prefix += "  "
    return "\n".join(blocks)
