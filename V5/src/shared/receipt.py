import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from .op_result import OpResult, err, ok


class Language(StrEnum):
    ZH = "zh_CN"
    EN = "en_US"


class Backend(StrEnum):
    TRT = "TensorRT"
    CUDA = "ONNX Cuda"
    DML = "ONNX DML"
    NCNN = "NCNN"
    CPU = "ONNX CPU"


class Encoder(StrEnum):
    CPU = "CPU"
    INTEL = "Intel"
    NVIDIA = "Nvidia"


_SETTINGS = {
    "language": Language,
    "model_backend": Backend,
    "ffmpeg_hw_encoder": Encoder,
}


@dataclass(frozen=True)
class InstallReceipt:
    created_at: str
    language: Language | None = None
    model_backend: Backend | None = None
    ffmpeg_hw_encoder: Encoder | None = None

    def settings_patch(self) -> dict:
        return {
            key: getattr(self, key)
            for key in _SETTINGS
            if getattr(self, key) is not None
        }


def _validate(data: dict) -> OpResult[InstallReceipt]:
    stamp = data.get("created_at")
    try:
        if not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo is None:
            return err(
                "Expected a timestamp with time zone",
                code="receipt_invalid",
                error_raw=stamp,
            )
        patch = {
            key: enum(data[key])
            for key, enum in _SETTINGS.items()
            if data.get(key) is not None
        }
        return ok(InstallReceipt(stamp, **patch))
    except (ValueError, TypeError) as exc:
        return err(
            "Invalid installation receipt", code="receipt_invalid", error_raw=exc
        )


def read_receipt(path: Path) -> OpResult[InstallReceipt | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ok()
    except OSError as exc:
        return err(
            "Cannot read installation receipt", code="receipt_read", error_raw=exc
        )
    except ValueError as exc:
        return err("Malformed receipt JSON", code="receipt_corrupt", error_raw=exc)
    if not isinstance(data, dict):
        return err(
            "Expected a receipt object",
            code="receipt_corrupt",
            error_raw=type(data).__name__,
        )
    return _validate(data)


def write_receipt(path: Path, receipt: InstallReceipt) -> OpResult[None]:
    data = {"created_at": receipt.created_at, **receipt.settings_patch()}
    validated = _validate(data)
    if not validated.is_ok:
        return validated
    temp = path.parent / "temp"
    draft = None
    try:
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=temp, delete=False
        ) as f:
            draft = Path(f.name)
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(draft, path)
        return ok()
    except OSError as exc:
        failure = err(
            f"Cannot write {path}", code="receipt_write", path=path, error_raw=exc
        )
        if draft:
            try:
                draft.unlink(missing_ok=True)
            except OSError as cleanup:
                return err(
                    "Could not remove draft",
                    code="cleanup",
                    error_raw=cleanup,
                    inner=failure,
                )
        return failure
