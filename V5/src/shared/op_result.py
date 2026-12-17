from dataclasses import dataclass
from dataclasses import field as dc_field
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


def ok(value: T | None = None) -> OpResult[T]:
    return OpResult(True, value)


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
    )
