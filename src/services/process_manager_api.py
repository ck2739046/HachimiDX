from __future__ import annotations

from src.core.schemas.op_result import OpResult, err
from src.core.tools import generate_uid
from src.core.tools.worker_result import WORKER_RESULT_FLAG

from .path_manage import PathManage
from .process_manager import ProcessManager, ProcessManagerSignals


def get_signals() -> ProcessManagerSignals:
    """Get ProcessManager signals for UI/subscribers."""
    return ProcessManager.get_instance().signals


def start(
    cmd: list[str],
    *,
    need_result: bool = False,
    runner_id: str | None = None,
) -> OpResult[str]:
    """Start a new process.

    Args:
        cmd: list[str] where cmd[0] is program, cmd[1:] are args.
        need_result: when True, the command is extended with
            ``--result-json <path>`` and the parsed result is delivered on
            ``RunnerEnded.result``. Only workers that must report a result need
            this; commands (ffmpeg) and workers whose outcome is fully described
            by the exit code should leave it False.
        runner_id: optional explicit runner_id (must be unique). When omitted,
            ProcessManager generates one; with ``need_result=True`` the result
            file is named after it.

    Returns:
        OpResult[str]: runner_id
    """
    mgr = ProcessManager.get_instance()

    if not isinstance(cmd, list) or not cmd:
        return err("cmd must be a non-empty list[str]")
    if not cmd[0] or not isinstance(cmd[0], str):
        return err("cmd[0] must be program path")

    rid = str(runner_id or "").strip() or None

    # 不需要结果的进程：保持原行为，runner_id 交给 ProcessManager 生成
    if not need_result:
        return mgr.start(cmd, runner_id=rid)

    for item in cmd:
        text = str(item)
        if text == WORKER_RESULT_FLAG or text.startswith(f"{WORKER_RESULT_FLAG}="):
            return err(f"cmd already contains result flag: {WORKER_RESULT_FLAG}")

    try:
        PathManage.WORKER_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return err("Failed to prepare worker result directory", error_raw=exc)

    def _start_once(worker_id: str) -> OpResult[str]:
        # 结果路径必须在启动前确定（通过 argv 传给 worker），
        # 所以 need_result 时必须先有 runner_id，再交给 ProcessManager。
        result_path = PathManage.get_worker_result_path(worker_id)
        return mgr.start(
            [*cmd, WORKER_RESULT_FLAG, str(result_path)],
            runner_id=worker_id,
        )

    if rid is not None:
        return _start_once(rid)

    last_error: OpResult[str] | None = None
    for _ in range(3):
        started = _start_once(generate_uid())
        if started.is_ok:
            return started

        # runner_id 冲突（极罕见）时重试；其它错误原样返回
        last_error = started
        if "already exists" not in (started.error_msg or ""):
            return started

    return err("Failed to allocate a unique runner_id for worker", inner=last_error)


def cancel(runner_id: str) -> OpResult[None]:
    """Cancel a running process by runner_id."""

    runner_id = str(runner_id or "").strip()
    if not runner_id:
        return err("runner_id is empty")

    mgr = ProcessManager.get_instance()
    return mgr.cancel(runner_id)
