"""worker 结果文件的契约与读写工具。

主程序与 worker 之间只在两个地方交换数据：

- 启动：命令行参数（仍是 ``--key value`` / 位置参数）；
- 结束：worker 把本模块定义的 JSON 写进 ``--result-json`` 指定路径。

结果文件就是 ``OpResult`` 的 JSON 形式（``is_ok / source / value / error_msg /
error_raw / inner``）。写入采用「同目录临时文件 + os.replace」，读方只会看到
完整的旧文件或新文件，不会读到写了一半的 JSON。
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from src.core.schemas.op_result import OpResult, err, ok

# worker 与主程序约定的命令行开关；两边都固定使用它
WORKER_RESULT_FLAG = "--result-json"

# 结果文件里 inner 链的最大深度，防止损坏文件造成无限递归
_MAX_INNER_DEPTH = 10

# error_raw 里保留的原始载荷长度上限
_RAW_PAYLOAD_LIMIT = 2000


def _raw_payload(payload: Any) -> str:
    """把原始载荷压成可放进 error_raw 的文本。"""

    text = repr(payload)
    if len(text) <= _RAW_PAYLOAD_LIMIT:
        return text
    return text[:_RAW_PAYLOAD_LIMIT] + "...(truncated)"


def extract_worker_result_path(
    argv: Sequence[str],
) -> OpResult[tuple[list[str], Path | None]]:
    """从参数列表里取出结果文件路径，其余参数按原顺序返回。

    支持 ``--result-json <path>`` 与 ``--result-json=<path>`` 两种写法，位置不限。
    缺路径参数时返回 err，而不是抛异常。
    """

    cleaned: list[str] = []
    result_path: Path | None = None
    items = [str(item) for item in argv]
    index = 0

    while index < len(items):
        item = items[index]
        if item == WORKER_RESULT_FLAG:
            if index + 1 >= len(items):
                return err(
                    f"{WORKER_RESULT_FLAG} requires a path argument",
                    error_raw=list(items),
                )
            result_path = Path(items[index + 1]).expanduser()
            index += 2
            continue
        if item.startswith(f"{WORKER_RESULT_FLAG}="):
            raw_path = item[len(WORKER_RESULT_FLAG) + 1 :].strip()
            if not raw_path:
                return err(
                    f"{WORKER_RESULT_FLAG} requires a path argument",
                    error_raw=list(items),
                )
            result_path = Path(raw_path).expanduser()
            index += 1
            continue
        cleaned.append(item)
        index += 1

    return ok((cleaned, result_path))


def write_worker_result(
    result_path: str | Path,
    result: OpResult[Any],
) -> OpResult[None]:
    """原子写入 worker 结果文件。"""

    path = Path(result_path)
    tmp_path: Path | None = None

    try:
        payload = encode_worker_result(result)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with tmp_path.open("w", encoding="utf-8", newline="\n") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2, default=str)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, path)
        return ok(None)
    except (OSError, TypeError, ValueError) as exc:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return err(f"Failed to write worker result file: {path}", error_raw=exc)


def read_worker_result(result_path: str | Path) -> OpResult[Any]:
    """读取并校验 worker 结果文件，返回 worker 的业务 OpResult。

    文件读取/JSON/结构错误也以失败 OpResult 返回；worker 自己报告的业务失败
    原样返回。
    """

    path = Path(result_path)
    if not path.is_file():
        return err(f"Worker result file not found: {path}", error_raw=str(path))

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return err(f"Failed to read worker result file: {path}", error_raw=exc)

    if not isinstance(payload, dict):
        return err(
            f"Invalid worker result file: {path}",
            error_raw=_raw_payload(payload),
        )

    decoded = _decode_op_result(payload)
    if not decoded.is_ok:
        return err(
            f"Invalid worker result file: {path}",
            error_raw=_raw_payload(payload),
            inner=decoded,
        )
    return decoded.value


def encode_worker_result(result: OpResult[Any]) -> dict[str, Any]:
    """把 OpResult 编码成结果文件的 JSON 对象（不做 IO）。"""

    if not isinstance(result, OpResult):
        raise TypeError(f"result must be an OpResult, got {type(result)!r}")

    return _encode_op_result(result, depth=0)


def decode_worker_result(payload: Any) -> OpResult[Any]:
    """校验并解码内存中的结果 JSON，返回 worker 的业务 OpResult。

    结构不合法时返回本模块构造的失败 OpResult；结构合法时原样返回业务结果
    （业务结果本身可能是失败的）。
    """

    if not isinstance(payload, dict):
        return err(
            "Worker result payload must be a JSON object",
            error_raw=_raw_payload(payload),
        )

    decoded = _decode_op_result(payload)
    if not decoded.is_ok:
        return err(
            "Invalid worker result payload",
            error_raw=_raw_payload(payload),
            inner=decoded,
        )
    return decoded.value


def _encode_op_result(result: OpResult[Any], depth: int = 0) -> dict[str, Any]:
    if depth > _MAX_INNER_DEPTH:
        raise ValueError("worker result inner chain is too deep")

    return {
        "is_ok": bool(result.is_ok),
        "source": str(result.source or ""),
        "value": result.value,
        "error_msg": str(result.error_msg or ""),
        "error_raw": result.error_raw,
        "inner": (
            _encode_op_result(result.inner, depth + 1)
            if result.inner is not None
            else None
        ),
    }


def _decode_op_result(payload: Any, depth: int = 0) -> OpResult[OpResult[Any]]:
    if depth > _MAX_INNER_DEPTH:
        return err(
            "worker result inner chain is too deep",
            error_raw=_raw_payload(payload),
        )
    if not isinstance(payload, dict):
        return err(
            "worker result payload block must be a JSON object",
            error_raw=_raw_payload(payload),
        )

    is_ok = payload.get("is_ok")
    if type(is_ok) is not bool:
        return err(
            "worker result field 'is_ok' must be a boolean",
            error_raw=_raw_payload(payload),
        )

    inner: OpResult[Any] | None = None
    inner_payload = payload.get("inner")
    if inner_payload is not None:
        inner_result = _decode_op_result(inner_payload, depth + 1)
        if not inner_result.is_ok:
            return err(
                "Invalid worker result inner payload",
                error_raw=_raw_payload(inner_payload),
                inner=inner_result,
            )
        inner = inner_result.value

    value = payload.get("value")
    error_msg = payload.get("error_msg", "")
    error_raw = payload.get("error_raw")
    source = payload.get("source", "")

    if error_msg is None:
        error_msg = ""
    if not isinstance(error_msg, str):
        return err(
            "worker result field 'error_msg' must be a string",
            error_raw=_raw_payload(payload),
        )
    if source is None:
        source = ""
    if not isinstance(source, str):
        return err(
            "worker result field 'source' must be a string",
            error_raw=_raw_payload(payload),
        )

    return ok(
        OpResult(
            is_ok=is_ok,
            source=source,
            value=value,
            error_msg=error_msg,
            error_raw=error_raw,
            inner=inner,
        )
    )
