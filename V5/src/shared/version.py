import json
import re
from dataclasses import dataclass, fields
from pathlib import Path
from urllib.parse import urlsplit

from .op_result import OpResult, err, ok


@dataclass(frozen=True)
class AppInfo:
    version: str
    edition: str
    author: str
    repo: str
    api_release_latest: str
    qq_group: str

    @property
    def is_lite(self) -> bool:
        return self.edition == "Lite"


def parse_version(raw: str) -> tuple[int, int, int] | None:
    """读取前三段数字。允许前导空白和 v/V，忽略后缀及第四段以后的内容。"""
    match = re.match(r"\s*v?([0-9]+)\.([0-9]+)\.([0-9]+)", raw, re.IGNORECASE)
    if match is None:
        return None

    major, minor, patch = match.groups()
    try:
        return int(major), int(minor), int(patch)
    except ValueError:
        # 超长的数字串可能超过 Python 的整数转换限制。
        return None


def _is_http_url(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False

    # 允许省略端口。格式错误或超出范围时，读取 port 会抛出 ValueError。
    if parts.port == 0:
        return False
    return not any(char.isspace() for char in url)


def read_version(path: Path) -> OpResult[AppInfo]:
    """读取发行信息，统一版本号和 Full / Lite 的大小写。"""

    def invalid(reason: object) -> OpResult[None]:
        return err(
            f"Invalid version file {path}",
            code="shared.version.read_or_validate_failed",
            path=path,
            error_raw=reason,
        )

    try:
        content = path.read_text(encoding="utf-8")
        data = json.loads(content)
        if not isinstance(data, dict):
            return invalid("Expected a JSON object")

        # AppInfo 的每个字段都必填，包括字符串形式的 QQ 群号。
        values = {}
        for field in fields(AppInfo):
            value = data.get(field.name)
            if not isinstance(value, str) or not value.strip():
                return invalid(field.name)
            values[field.name] = value.strip()

        # 特殊处理: version/edition 规范化
        # 例如 V01.2.3-dev 和 fUlL 分别规范成 1.2.3 和 Full。
        version = parse_version(values["version"])
        edition = values["edition"].capitalize()
        if version is None or edition not in ("Lite", "Full"):
            return invalid((values["version"], values["edition"]))
        # 更新为规范化的值
        major, minor, patch = version
        values["version"] = f"{major}.{minor}.{patch}"
        values["edition"] = edition

        info = AppInfo(**values)
        if not _is_http_url(info.repo) or not _is_http_url(info.api_release_latest):
            return invalid((info.repo, info.api_release_latest))
        return ok(info)
    except (OSError, ValueError) as exc:
        return invalid(exc)
