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
    created_at = data.get("created_at")
    try:
        # 校验 created_at 是否为带时区的 ISO 格式时间戳
        if (
            not isinstance(created_at, str)
            or datetime.fromisoformat(created_at).tzinfo is None
        ):
            return err(
                "Expected a timestamp with a time zone in the installation receipt",
                code="shared.receipt.invalid_fields",
                error_raw=created_at,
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

        receipt = InstallReceipt(created_at=created_at, **patch)
        return ok(receipt)
    except (ValueError, TypeError) as exc:
        return err(
            "Invalid installation receipt",
            code="shared.receipt.invalid_fields",
            error_raw=exc,
        )


def read_receipt(path: Path) -> OpResult[InstallReceipt | None]:
    try:
        content = path.read_text(encoding="utf-8")
        data = json.loads(content)
    except FileNotFoundError:
        # 没有 receipt 是正常的
        # installer 生成的 receipt 被 app 消费后就会被删除
        return ok()
    except OSError as exc:
        return err(
            "Cannot read the installation receipt",
            code="shared.receipt.read_failed",
            error_raw=exc,
        )
    except ValueError as exc:
        return err(
            "Invalid JSON in the installation receipt",
            code="shared.receipt.invalid_format",
            error_raw=exc,
        )
    if not isinstance(data, dict):
        return err(
            "Expected a JSON object in the installation receipt",
            code="shared.receipt.invalid_format",
            error_raw=type(data).__name__,
        )
    return _validate(data)


def write_receipt(path: Path, receipt: InstallReceipt) -> OpResult[None]:
    # 转成 dict 供 json.dump() 使用
    data = {"created_at": receipt.created_at}
    data.update(receipt.settings_patch())

    # 先验证内容，再创建临时文件。
    validation_result = _validate(data)
    if not validation_result.is_ok:
        return validation_result

    # 临时文件和正式文件在同一磁盘。写完、同步并关闭句柄后才能原子替换。
    temp = path.parent / "temp"
    draft = None
    try:
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=temp, delete=False
        ) as draft_file:
            draft = Path(draft_file.name)
            json.dump(data, draft_file, indent=2)
            draft_file.flush()
            os.fsync(draft_file.fileno())
        os.replace(draft, path)
        return ok()
    except OSError as exc:
        failure = err(
            f"Cannot write the installation receipt to {path}",
            code="shared.receipt.write_failed",
            path=path,
            error_raw=exc,
        )
        # 写入失败时只清理本次草稿，保留上次成功安装的记录。
        if draft is not None:
            try:
                draft.unlink(missing_ok=True)
            except OSError as cleanup:
                return err(
                    "Cannot delete the temporary installation receipt file",
                    code="shared.receipt.draft_cleanup_failed",
                    error_raw=cleanup,
                    inner=failure,
                )
        return failure
