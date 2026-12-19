from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

from shared.op_result import OpResult, err, ok

from .archive import URL


def download(path: Path, notify) -> OpResult:
    notify("download", url=URL)
    try:
        request = Request(URL, headers={"User-Agent": "HachimiDX-Installer/5"})
        with urlopen(request, timeout=60) as response, path.open("wb") as out:
            length = response.headers.get("Content-Length", "")
            total = int(length) if length.isdecimal() else 0
            size = 0
            while chunk := response.read(1024 * 1024):
                size += out.write(chunk)
                notify("progress", completed=size, total=total)
        return ok()
    except (OSError, HTTPException, ValueError) as exc:
        return err(
            "TensorRT download failed",
            code="download_failed",
            error_raw=(URL, path, exc),
        )
