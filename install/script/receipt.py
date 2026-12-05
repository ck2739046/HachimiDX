"""
安装结果交接到 data/install_receipt.json

receipt 的键名直接复用主程序 settings.json 的字段名（SettingsModel），
主程序启动时会把它们原样交给 SettingsManage.set_many()。
因此这里的键名必须与 src/core/schemas/settings_model.py 保持同步。
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from .op_result import OpResult, err, ok


def _build_payload(
    *,
    language: str | None,
    model_backend: str | None,
    ffmpeg_hw_encoder: str | None,
) -> dict[str, str]:
    """构造 JSON 内容，空字段直接省略。"""

    payload: dict[str, str] = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    if language:
        payload["language"] = language
    if model_backend:
        payload["model_backend"] = model_backend
    if ffmpeg_hw_encoder:
        payload["ffmpeg_hw_encoder"] = ffmpeg_hw_encoder

    return payload


def write_receipt(
    root: Path,
    *,
    language: str | None = None,
    model_backend: str | None = None,
    ffmpeg_hw_encoder: str | None = None,
) -> OpResult[Path]:
    """
    先写到 data/temp 的临时文件，再 os.replace 到目标路径。

    Returns:
        ok(target_path) 写入成功
    """

    temp_name: str | None = None
    try:
        payload = _build_payload(
            language=language,
            model_backend=model_backend,
            ffmpeg_hw_encoder=ffmpeg_hw_encoder,
        )
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

        temp_dir = Path(root) / "data" / "temp"
        final_target = Path(root) / "data" / "install_receipt.json"

        temp_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix="install_receipt_", suffix=".tmp", dir=str(temp_dir)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise

        # 直接覆盖旧 receipt
        os.replace(temp_name, final_target)
        temp_name = None
        return ok(final_target)

    except Exception as e:
        return err("failed to write install receipt", error_raw=e)

    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
