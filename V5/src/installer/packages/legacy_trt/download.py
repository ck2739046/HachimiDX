from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

from shared.op_result import OpResult, err, ok

from .archive import URL

_CHUNK_BYTES = 1024 * 1024


def download(path: Path, notify: Callable) -> OpResult[None]:
    """分块写入临时 ZIP。进度统一以字节通知 CLI。"""
    notify("legacy_trt.download.start", url=URL)
    try:
        request = Request(URL, headers={"User-Agent": "HachimiDX-Installer/5"})
        with urlopen(request, timeout=60) as response, path.open("wb") as out:
            # 未提供总长度时传 0，CLI 仍可以显示已下载的字节数。
            length_header = response.headers.get("Content-Length", "")
            total_bytes = int(length_header) if length_header.isdecimal() else 0

            completed_bytes = 0
            while chunk := response.read(_CHUNK_BYTES):
                completed_bytes += out.write(chunk)
                notify(
                    "event.legacy_trt.download_progress",
                    completed=completed_bytes,
                    total=total_bytes,
                )
        # 分块读取时，连接提前结束可能只返回空字节串，不会抛出异常。
        if completed_bytes < total_bytes:
            return err(
                "Incomplete TensorRT download",
                code="legacy_trt.download.incomplete",
                missing=total_bytes - completed_bytes,
                error_raw=(URL, path, completed_bytes, total_bytes),
            )
        return ok()
    except (OSError, HTTPException, ValueError) as exc:
        return err(
            "TensorRT download failed",
            code="legacy_trt.download.failed",
            error_raw=(URL, path, exc),
        )
