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
        return self.edition == "lite"


def parse_version(raw: str) -> tuple[int, int, int] | None:
    match = re.match(
        r"\s*v?([0-9]+)\.([0-9]+)\.([0-9]+)(?!\d|\.\d)", raw, re.IGNORECASE
    )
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
        info = AppInfo(**values)
        if not parse_version(info.version) or info.edition not in ("lite", "full"):
            return invalid((info.version, info.edition))
        if not _http(info.repo) or not _http(info.api_release_latest):
            return invalid((info.repo, info.api_release_latest))
        return ok(info)
    except (OSError, ValueError) as exc:
        return invalid(exc)
