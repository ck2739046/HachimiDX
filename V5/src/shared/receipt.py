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
        # 筛选本 InstallReceipt 实例的属性
        # 仅保留那些在 _SETTINGS 中定义的键，并且值不为 None
        # 此处不检查对应 key 的 value 是否为合法的枚举类型
        # 因为在创建 InstallReceipt 实例时已经进行了类型检查
        patch = {}
        for key in _SETTINGS:
            value = getattr(self, key)
            if value is not None:
                patch[key] = value
        return patch


def _validate(data: dict) -> OpResult[InstallReceipt]:
    stamp = data.get("created_at")
    try:
        # 校验 created_at 是否为带时区的 ISO 格式时间戳
        if not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo is None:
            return err(
                "Expected a timestamp with time zone",
                code="receipt_invalid",
                error_raw=stamp,
            )

        #  筛选传入数据的 keys, 仅保留那些在 _SETTINGS 中定义的键
        #  再检查这些 key 的 value 能否被正确转换为对应的枚举类型
        patch = {}
        # 遍历 _SETTINGS 中的每个键值对
        for key, enum_type in _SETTINGS.items():
            # 获取传入数据中对应键的值
            value = data.get(key)
            if value is not None:
                # 尝试将其转换为相应的枚举类型
                patch[key] = enum_type(value)

        return ok(InstallReceipt(stamp, **patch))
    except (ValueError, TypeError) as exc:
        return err(
            "Invalid installation receipt", code="receipt_invalid", error_raw=exc
        )


def read_receipt(path: Path) -> OpResult[InstallReceipt | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        # 没有 receipt 是正常的
        # installer 生成的 receipt 被 app 消费后就会被删除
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
    # 转成 dict 供 json.dump() 使用
    data = {"created_at": receipt.created_at, **receipt.settings_patch()}
    # 写入文件前先校验一下
    validated: OpResult[InstallReceipt] = _validate(data)
    if not validated.is_ok:
        return validated
    # 通过校验，开始写入文件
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
