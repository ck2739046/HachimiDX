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
    def is_lite(self):
        return self.edition == "Lite"


def parse_version(raw: str) -> tuple[int, int, int] | None:
    # 开头允许任意个空白字符
    # 可选的前缀 v 或 V
    # 提取 x.y.z (0-9)
    # 静默忽略后续内容
    match = re.match(r"\s*v?([0-9]+)\.([0-9]+)\.([0-9]+)", raw, re.IGNORECASE)
    if match:
        try:
            return tuple(map(int, match.groups()))
        except ValueError:
            return None
    return None


def _http(url):
    parts = urlsplit(url)
    return (
        parts.scheme in ("http", "https")
        and parts.hostname
        and parts.port != 0
        and not any(c.isspace() for c in url)
    )


def read_version(path: Path) -> OpResult[AppInfo]:
    def invalid(reason):
        return err(
            f"Invalid version file {path}", code="version", path=path, error_raw=reason
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return invalid("Expected a JSON object")
        values = {}
        for field in fields(AppInfo):
            value = data.get(field.name)
            if not isinstance(value, str) or not value.strip():
                return invalid(field.name)
            values[field.name] = value.strip()

        # 特殊处理: version/edition 规范化
        version = parse_version(values["version"])
        edition = values["edition"].capitalize()
        if version is None or edition not in ("Lite", "Full"):
            return invalid((values["version"], values["edition"]))
        # 更新为规范化的值
        values["version"] = ".".join(map(str, version))
        values["edition"] = edition

        info = AppInfo(**values)
        if not _http(info.repo) or not _http(info.api_release_latest):
            return invalid((info.repo, info.api_release_latest))
        return ok(info)
    except (OSError, ValueError) as exc:
        return invalid(exc)
