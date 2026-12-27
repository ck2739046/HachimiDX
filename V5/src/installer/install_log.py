"""安装器和 pip 依次追加同一份草稿，启动器在写入结束后发布。"""

import os
from pathlib import Path

from shared.op_result import OpResult, err, ok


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

        # 即使第一块已有可读文字也要读到末尾。提前关窗可能截断最后一个 UTF-8 字符。
        has_text = False
        with draft.open(encoding="utf-8") as stream:
            while block := stream.read(64 * 1024):
                if not block.isspace():
                    has_text = True
        if not has_text:
            return err(
                "Empty installation log",
                code="bootstrap.log.empty",
                error_raw=(draft, formal),
            )
        # 校验通过并关闭文件后再原子替换。多个会话共用正式路径，最后发布的生效。
        os.replace(draft, formal)
        return ok()
    except (OSError, UnicodeError) as exc:
        return err(
            "Cannot publish installation log",
            code="bootstrap.log.finish_failed",
            error_raw=(draft, formal, exc),
        )
