import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.core.schemas.op_result import OpResult, err, ok

from .path_manage import PathManage

# 版本号只接受 x.x.x 三段数字；其后的非数字后缀（dev / beta / rc 等）一律忽略。
# 第四段数字（如 1.6.5.1）仍视为非法版本号。
_VERSION_RE = re.compile(
    r"\s*v?([0-9]+)\.([0-9]+)\.([0-9]+)(?!\d)(?!\.\d)", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class AppInfo:
    version: str
    edition: str
    author: str
    repo: str
    api_release_latest: str
    qq_group: str

    @property
    def is_lite(self) -> bool:
        return self.edition == "lite"

    @property
    def display_name(self) -> str:
        """应用显示名：从 repo URL 取仓库名，Lite 版追加 -Lite。"""
        path = urlparse(self.repo).path.rstrip("/")
        name = path.rsplit("/", 1)[-1].removesuffix(".git")
        return f"{name}-Lite" if self.is_lite else name


_REQUIRED_KEYS = (
    "version",
    "edition",
    "author",
    "repo",
    "api_release_latest",
    "qq_group",
)
_EDITIONS = ("full", "lite")


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _is_repo_url(value: str) -> bool:
    parsed = urlparse(value)
    return (
        parsed.scheme in ("http", "https")
        and bool(parsed.netloc)
        and bool(parsed.path.strip("/"))
    )


class AppInfoManage:
    _info: AppInfo | None = None

    @staticmethod
    def parse_version(raw: str) -> tuple[int, int, int] | None:
        """解析 x.x.x 正式版本号；其后的非数字后缀忽略。"""
        match = _VERSION_RE.match(raw.strip())
        if match is None:
            return None

        major, minor, patch = (int(part) for part in match.groups())
        return major, minor, patch

    @classmethod
    def load(cls, path: Path | None = None) -> OpResult[AppInfo]:
        """读取并完整校验 version.json；默认路径由 PathManage 提供。"""
        if path is None:
            path = PathManage.VERSION_JSON_PATH

        if not path.is_file():
            return err(f"Version file not found: {path}")

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            return err(f"Failed to read version file: {path}", error_raw=e)

        if not isinstance(data, dict):
            return err(f"Version file root must be a JSON object: {path}")

        values: dict[str, str] = {}
        for key in _REQUIRED_KEYS:
            raw = data.get(key)
            if not isinstance(raw, str) or not raw.strip():
                return err(f"Version file field '{key}' is missing or empty: {path}")
            values[key] = raw.strip()

        values["edition"] = values["edition"].lower()
        if values["edition"] not in _EDITIONS:
            return err(
                "Version file field 'edition' must be 'full' or 'lite', "
                f"got: {values['edition']!r}: {path}"
            )

        version_key = cls.parse_version(values["version"])
        if version_key is None:
            return err(
                "Version file field 'version' must be x.x.x: "
                f"{values['version']!r}: {path}"
            )
        # 后缀一律丢弃，统一保存为 x.x.x
        values["version"] = ".".join(str(part) for part in version_key)

        if not _is_repo_url(values["repo"]):
            return err(
                "Version file field 'repo' must be a valid http(s) repository URL, "
                f"got: {values['repo']!r}: {path}"
            )

        if not _is_http_url(values["api_release_latest"]):
            return err(
                "Version file field 'api_release_latest' must be a valid http(s) URL, "
                f"got: {values['api_release_latest']!r}: {path}"
            )

        return ok(AppInfo(**values))

    @classmethod
    def init(cls) -> OpResult[None]:
        if cls._info is not None:
            return ok()

        result = cls.load()
        if not result.is_ok:
            return err("Failed to initialize AppInfoManage.", inner=result)

        cls._info = result.value
        return ok()

    @classmethod
    def get(cls) -> AppInfo:
        if cls._info is None:
            raise RuntimeError("AppInfoManage is not initialized.")
        return cls._info

    @classmethod
    def is_lite(cls) -> bool:
        return cls.get().is_lite

    @classmethod
    def display_name(cls) -> str:
        return cls.get().display_name
