"""
消费安装器交接文件 data/install_receipt.json。

安装器安装成功后写入 receipt
主程序启动时读取其中的设置项，写入 settings 后删除 receipt

必须在 I18nManage.init() 之前调用，receipt 里的语言才能在本次启动生效。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.core.schemas.op_result import OpResult, err, ok

from .path_manage import PathManage
from .settings_manage import SettingsManage

# receipt 直接使用 settings 的键名（installer 侧见 install/script/receipt.py），
# 这里只应用 settings 认识的字段，created_at 等其余字段忽略。
_RECEIPT_SETTING_KEYS: tuple[str, ...] = (
    "language",
    "model_backend",
    "ffmpeg_hw_encoder",
)


@dataclass(frozen=True, slots=True)
class ReceiptApplyResult:
    """一次消费的结果；模块本身不输出，展示交给调用方。"""

    found: bool = False
    applied: dict[str, Any] = field(default_factory=dict)
    removed: bool = False
    remove_error: str | None = None


class InstallReceiptManage:
    @classmethod
    def consume(cls) -> OpResult[ReceiptApplyResult]:
        """读取并应用 receipt，然后删除文件。

        - receipt 不存在：正常返回 found=False，不视为错误。
        - 文件无法解析：删除坏文件并返回 err（安装器下次安装会重新写入）。
        - 写入 settings 失败：保留 receipt 并返回 err，下次启动重试。
        """
        path = PathManage.INSTALL_RECEIPT_PATH
        if not path.is_file():
            return ok(ReceiptApplyResult())

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            cls._remove(path)
            return err("Failed to read install receipt", error_raw=e)

        if not isinstance(data, dict):
            cls._remove(path)
            return err(
                "Install receipt root must be a JSON object, "
                f"got {type(data).__name__}: {path}"
            )

        changes: dict[str, Any] = {
            key: data[key]
            for key in _RECEIPT_SETTING_KEYS
            if data.get(key) is not None
        }

        if changes:
            result = SettingsManage.set_many(changes)
            if not result.is_ok:
                # receipt 留着，下次启动重试（例如当前版本还不认识新版本写入的取值）
                return err("Failed to apply install receipt", inner=result)

        remove_error = cls._remove(path)
        return ok(
            ReceiptApplyResult(
                found=True,
                applied=changes,
                removed=remove_error is None,
                remove_error=remove_error,
            )
        )

    @staticmethod
    def _remove(path: Path) -> str | None:
        """删除 receipt；返回 None 表示文件已不存在，否则返回失败原因。"""
        try:
            os.unlink(path)
            return None
        except FileNotFoundError:
            return None
        except OSError as e:
            return str(e) or repr(e)
