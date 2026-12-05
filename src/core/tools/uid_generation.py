from collections.abc import Callable

import nanoid

from src.core.schemas.op_result import OpResult, err, ok


def generate_uid(size: int = 10) -> str:
    return str(nanoid.generate(size=size)).strip()


def generate_unique_uid(
    is_taken: Callable[[str], bool],
    *,
    attempts: int = 3,
    size: int = 10,
) -> OpResult[str]:
    """生成一个未被占用的 uid。

    Args:
        is_taken: 判断候选 uid 是否已被占用。
        attempts: 最多尝试次数。
        size: 传给 generate_uid 的长度。

    Returns:
        OpResult[str]: 成功时 value 为可用 uid；全部冲突时返回 err。
    """

    attempts = max(1, attempts)
    for _ in range(attempts):
        uid = generate_uid(size)
        if not is_taken(uid):
            return ok(uid)

    return err(f"Failed to generate a unique uid after {attempts} attempts")
