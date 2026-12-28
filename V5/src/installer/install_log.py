"""安装器和 pip 依次追加同一份草稿，启动器在写入结束后发布。"""

import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from shared.op_result import OpResult, err, ok

# 只匹配 pip 时间戳后的候选包枚举，保留其他跳过原因和诊断正文。
_PIP_CANDIDATE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2},\d{3}[ \t]+(?:"
    r"Found link |"
    r"Skipping link: none of the wheel's tags |"
    r"Skipping link: not a file: |"
    r"Skipping link: unsupported archive format: |"
    r"Skipping link: v?\d[\w.!+-]* Requires-Python |"
    r"Given no hashes to check \d+ links for project .+: discarding no candidates\r?\n?\Z"
    r")"
)


def prepare_log(draft: Path, formal: Path) -> OpResult[None]:
    """开窗前验证目标并创建空草稿，旧日志始终留到发布时才替换。"""
    try:
        formal.parent.mkdir(parents=True, exist_ok=True)
        if formal.exists() and not formal.is_file():
            return err(
                "Invalid installation log path",
                code="bootstrap.log.start_failed",
                error_raw=formal,
            )
        draft.touch(exist_ok=False)
        return ok()
    except OSError as exc:
        return err(
            "Cannot prepare installation log",
            code="bootstrap.log.start_failed",
            error_raw=(draft, formal, exc),
        )


class InstallLog:
    """保留第一次日志错误，交给入口统一报告，避免日志失败触发重装。"""

    def __init__(self, path: Path) -> None:
        self.path = path.absolute()
        self.failure: OpResult[None] | None = None

    def append(self, text: str) -> None:
        if self.failure is not None:
            return
        try:
            # 每次写完关闭，下一次追加可能来自另一个 Python 的 pip。
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(text + "\n")
        except (OSError, UnicodeError) as exc:
            self._record_failure(exc)

    def size(self) -> int:
        """仅用于标注 pip 是否写出了原生明细。"""
        if self.failure is not None:
            return 0
        try:
            return self.path.stat().st_size
        except OSError as exc:
            self._record_failure(exc)
            return 0

    def _record_failure(self, exc: OSError | UnicodeError) -> None:
        self.failure = err(
            "Cannot write installation log",
            code="bootstrap.log.finish_failed",
            error_raw=(self.path, exc),
        )
        # 安装失败时仍应发布诊断。另用标记告知启动器草稿本身损坏。
        marker = self.path.with_suffix(".failed")
        try:
            marker.touch()
        except OSError as marker_error:
            # 磁盘已满时可能无法创建新文件。把草稿本身改名也能阻止发布。
            try:
                self.path.rename(marker)
            except OSError as rename_error:
                self.failure = err(
                    "Cannot mark incomplete log",
                    code="bootstrap.log.incomplete",
                    error_raw=(marker, marker_error, rename_error),
                    inner=self.failure,
                )


def _copy_log(draft: Path, filtered: Path) -> bool:
    """逐行校验 UTF-8，原样复制保留行，返回过滤后是否还有有效文本。"""
    has_text = False
    with (
        draft.open(encoding="utf-8", newline="") as source,
        filtered.open("w", encoding="utf-8", newline="") as target,
    ):
        for line in source:
            if _PIP_CANDIDATE.match(line):
                continue
            target.write(line)
            if not line.isspace():
                has_text = True
    return has_text


def publish_log(draft: Path, formal: Path) -> OpResult[None]:
    """提前关窗也保留已写出的有效文本。发布失败时保留原件和草稿。"""
    try:
        marker = draft.with_suffix(".failed")
        if marker.exists():
            return err(
                "Incomplete installation log",
                code="bootstrap.log.incomplete",
                error_raw=(draft, marker, formal),
            )

        # 在会话内生成副本，正式日志替换成功前保留完整草稿。
        with TemporaryDirectory(dir=draft.parent) as folder:
            filtered = Path(folder) / draft.name
            if not _copy_log(draft, filtered):
                return err(
                    "Empty installation log",
                    code="bootstrap.log.empty",
                    error_raw=(draft, formal),
                )
            os.replace(filtered, formal)
        draft.unlink()
        return ok()
    except (OSError, UnicodeError) as exc:
        return err(
            "Cannot publish installation log",
            code="bootstrap.log.finish_failed",
            error_raw=(draft, formal, exc),
        )
