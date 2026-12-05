from dataclasses import dataclass

from src.core.schemas.model_inference_config import (
    get_model_backend_id,
    get_model_group,
)
from src.services import ModelInferenceManage


@dataclass(frozen=True, slots=True)
class InferenceDeviceItem:
    device_id: str
    name: str
    half_supported: bool


@dataclass(frozen=True, slots=True)
class ModelInferenceView:
    status_text: str
    is_usable: bool
    show_convert: bool
    half: bool | None
    device_half: bool
    model_group: str | None
    detail: str | None = None


def device_items_from_worker_value(
    worker_value: object, backend: str
) -> list[InferenceDeviceItem]:
    """把 check_device_worker 的 result.value 转成 UI 设备项。

    输入形如 ``{"runtime": "onnx_cuda", "devices": [{"device_id": ..., ...}]}``；
    这里只做形状校验，并按后端过滤/规范化（规范化依赖 services 层）。
    """

    if not isinstance(worker_value, dict):
        return []

    devices = worker_value.get("devices")
    if not isinstance(devices, list):
        return []

    results: list[InferenceDeviceItem] = []
    seen_device_ids: set[str] = set()

    for device in devices:
        if not isinstance(device, dict):
            continue
        device_id = device.get("device_id")
        name = device.get("name")
        half = device.get("half")
        if (
            not isinstance(device_id, str)
            or not isinstance(name, str)
            or type(half) is not bool
        ):
            continue
        device_id = device_id.strip()
        name = name.strip()
        if not device_id or not name:
            continue
        if not ModelInferenceManage.is_inference_device_supported_by_backend(
            backend, device_id
        ):
            continue

        normalized_id = ModelInferenceManage.normalize_inference_device_id(device_id)
        if normalized_id is None or normalized_id in seen_device_ids:
            continue

        seen_device_ids.add(normalized_id)
        results.append(
            InferenceDeviceItem(
                device_id=normalized_id,
                name=name,
                half_supported=half,
            )
        )

    return results


def get_backend_id(backend: str) -> str | None:
    return get_model_backend_id(backend)


def get_backend_model_group(backend: str) -> str | None:
    return get_model_group(backend)


def inspect_model(backend: str, device_half: bool | None) -> ModelInferenceView | None:
    if device_half is None:
        return None

    result = ModelInferenceManage.inspect(backend, device_half=device_half)
    if not result.is_ok:
        return ModelInferenceView(
            status_text="error",
            is_usable=False,
            show_convert=True,
            half=None,
            device_half=device_half,
            model_group=get_model_group(backend),
            detail=result.error_msg,
        )

    value = result.value
    return ModelInferenceView(
        status_text=value.status,
        is_usable=value.is_usable,
        show_convert=not value.is_usable,
        half=value.half,
        device_half=device_half,
        model_group=value.model_group,
    )
