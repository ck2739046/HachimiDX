from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

from src.core.schemas.op_result import OpResult, err, ok
from src.core.tools import generate_unique_uid
from src.core.tools.worker_result import read_worker_result

from .path_manage import PathManage
from .watchdog import kill_process_tree


@dataclass(slots=True)
class RunnerEnded:
    runner_id: str
    exit_code: int | None = None
    crashed: bool = False
    cancelled: bool = False
    error_msg: str | None = None
    error_raw: Any = None
    # 通过 --result-json 回传的业务结果；worker 未要求结果或结果文件缺失时为 None
    result: OpResult[Any] | None = None


class ProcessManagerSignals(QObject):
    runner_output = pyqtSignal(str, str, object)  # (runner_id, stream, bytes)
    runner_ended = pyqtSignal(str, object)  # (runner_id, RunnerEnded)


class ProcessManager(QObject):
    """Centralized QProcess manager.

    Responsibilities (minimal):
    - Own all QProcess instances.
    - Assign/accept runner_id.
    - Forward raw stdout/stderr bytes with runner_id and stream.
    - Read the optional worker result file derived from runner_id.
    - Emit ended signal with runner_id.

    Singleton lifecycle:
    - get_instance(): lazy singleton creation (auto-initializes)
    """

    _instance: ProcessManager | None = None

    @classmethod
    def get_instance(cls) -> ProcessManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.signals = ProcessManagerSignals()

        # 每 50ms 发送一轮信号
        self._flush_interval_ms: int = 50

        # dict: runner_id -> QProcess
        self._procs: dict[str, QProcess] = {}

        # dict: runner_id -> stream -> output buffer
        self._buffers: dict[str, dict[str, bytearray]] = {}

        # 记录有哪些 runner_id 请求取消了
        # 临时存着，等 process 真正结束后会删掉
        self._cancel_requested: set[str] = set()

        # dict: runner_id -> last error message
        # 临时存着，等 process 结束后会删掉
        self._last_error: dict[str, str] = {}

        # 启动总定时器
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(self._flush_interval_ms)
        self._flush_timer.timeout.connect(self._flush_all_buffers)
        self._flush_timer.start()

    # -------------------
    # Public operations
    # -------------------

    def is_runner_id_taken(self, runner_id: str) -> bool:
        """该 runner_id 是否已被运行中的进程占用。"""

        return str(runner_id).strip() in self._procs

    def start(
        self,
        cmd: list[str],
        *,
        runner_id: str | None = None,
    ) -> OpResult[str]:

        rid = str(runner_id or "").strip()
        if not rid:
            generated = generate_unique_uid(self.is_runner_id_taken)
            if not generated.is_ok:
                return generated
            rid = generated.value
        elif self.is_runner_id_taken(rid):
            return err(f"runner_id already exists: {rid}")

        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)

        program = cmd[0]
        args = cmd[1:]

        process.setProgram(program)
        process.setArguments(args)

        self._procs[rid] = process
        self._buffers[rid] = {
            "stdout": bytearray(),
            "stderr": bytearray(),
        }

        process.readyReadStandardOutput.connect(
            lambda rid=rid: self._on_ready_read(rid, "stdout")
        )
        process.readyReadStandardError.connect(
            lambda rid=rid: self._on_ready_read(rid, "stderr")
        )
        process.finished.connect(
            lambda code, status, rid=rid: self._on_finished(rid, int(code), status)
        )
        process.errorOccurred.connect(lambda e, rid=rid: self._on_error(rid, e))

        # 延迟发送开始文本
        start_msg = f"\n-\n{'=' * 30}\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Task_id '{rid}' start.\n-\n{', '.join(cmd)}\n-\n"
        QTimer.singleShot(
            0,
            lambda rid=rid: self.signals.runner_output.emit(
                rid, "stdout", bytes(start_msg, "utf-8")
            ),
        )

        process.start()

        return ok(rid)

    def cancel(self, runner_id: str) -> OpResult[None]:

        rid = str(runner_id).strip()

        proc = self._procs.get(rid)
        if proc is None:
            return err(f"runner_id not found: {rid}")

        self._cancel_requested.add(rid)

        try:
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.terminate()
                QTimer.singleShot(400, lambda rid=rid: self._force_kill_if_running(rid))
        except Exception as e:
            return err("Failed to cancel process", error_raw=e)

        return ok(None)

    def kill_all_running(self) -> None:
        """
        同步强杀所有正在运行的子进程
        对每个进程的整棵进程树执行 psutil kill
        """
        for rid in list(self._procs.keys()):
            self._force_kill_if_running(rid)

    # -------------------
    # Internal helpers
    # -------------------

    def _on_ready_read(self, runner_id: str, stream: str) -> None:

        proc = self._procs.get(runner_id)
        if proc is None:
            return

        if stream == "stdout":
            data = proc.readAllStandardOutput()
        else:
            data = proc.readAllStandardError()
        if not data:
            return

        runner_buffers = self._buffers.get(runner_id)
        if runner_buffers is None:
            runner_buffers = {
                "stdout": bytearray(),
                "stderr": bytearray(),
            }
            self._buffers[runner_id] = runner_buffers

        runner_buffers[stream].extend(bytes(data))

    def _flush_all_buffers(self) -> None:
        # Emit at most once per interval per runner.
        for rid in list(self._buffers):
            self._flush_one_buffer(rid)

    def _flush_one_buffer(self, runner_id: str) -> None:
        runner_buffers = self._buffers.get(runner_id)
        if runner_buffers is None:
            return
        for stream in ("stdout", "stderr"):
            buf = runner_buffers[stream]
            if not buf:
                continue
            payload = bytes(buf)
            buf.clear()
            try:
                self.signals.runner_output.emit(runner_id, stream, payload)
            except Exception:
                pass

    def _read_remaining_output(self, runner_id: str) -> None:
        self._on_ready_read(runner_id, "stdout")
        self._on_ready_read(runner_id, "stderr")

    def _on_finished(
        self, runner_id: str, exit_code: int, exit_status: QProcess.ExitStatus
    ) -> None:
        if runner_id not in self._procs:
            return

        self._read_remaining_output(runner_id)
        self._flush_one_buffer(runner_id)

        cancelled = runner_id in self._cancel_requested
        crashed = exit_status == QProcess.ExitStatus.CrashExit
        error_msg = self._last_error.get(runner_id)
        result = self._load_result(runner_id)

        ended = RunnerEnded(
            runner_id=runner_id,
            exit_code=exit_code,
            crashed=bool(crashed),
            cancelled=bool(cancelled),
            error_msg=error_msg,
            result=result,
        )
        self._emit_and_cleanup_ended(runner_id, ended)

    def _on_error(self, runner_id: str, err_type: QProcess.ProcessError) -> None:

        if runner_id not in self._procs:
            return

        # 从 error_type 获取错误信息
        self._last_error[runner_id] = getattr(err_type, "name", str(err_type))

        # 一般情况下，finished() 会被调用，从而触发 ended 信号
        # 但是某些错误不会触发 finished()，所以这里也做一次检查
        proc = self._procs.get(runner_id)
        if proc is None:
            return
        try:
            is_not_running = proc.state() == QProcess.ProcessState.NotRunning
        except RuntimeError:
            # QProcess 的 C++ 对象已被 deleteLater() 销毁
            # _on_finished 先于本槽执行，此时无需重复清理
            return
        if is_not_running:
            self._read_remaining_output(runner_id)
            self._flush_one_buffer(runner_id)
            result = self._load_result(runner_id)
            ended = RunnerEnded(
                runner_id=runner_id,
                exit_code=None,
                crashed=False,
                cancelled=(runner_id in self._cancel_requested),
                error_msg=self._last_error.get(runner_id),
                result=result,
            )
            self._emit_and_cleanup_ended(runner_id, ended)

    def _force_kill_if_running(self, runner_id: str) -> None:

        proc = self._procs.get(runner_id)
        if proc is None:
            return
        try:
            if proc.state() == QProcess.ProcessState.NotRunning:
                return
        except RuntimeError:
            # QProcess 的 C++ 对象已被销毁
            return

        pid = int(proc.processId())
        if pid <= 0:
            proc.kill()
            return

        # 对每个进程的整棵进程树执行 psutil kill
        kill_process_tree(pid)

    def _load_result(self, runner_id: str) -> OpResult[Any] | None:
        """按 runner_id 推导结果路径并读取，读取后删除结果文件。

        文件不存在视为该 runner 没有回传结果，返回 None；文件存在但读取/校验
        失败时，read_worker_result() 会返回一个失败 OpResult。
        """

        result_path = PathManage.get_worker_result_path(runner_id)
        if not result_path.is_file():
            return None

        try:
            return read_worker_result(result_path)
        finally:
            # 结果已经读进内存，立即删除；读取失败也删除。
            # 删除失败不影响本次结果，启动时会兜底清理残留。
            try:
                result_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _emit_and_cleanup_ended(self, runner_id: str, ended: RunnerEnded) -> None:
        try:
            # 先发送结束文本
            end_msg = f"\n-\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Task_id '{runner_id}' ended.\n-\n"
            self.signals.runner_output.emit(
                runner_id, "stdout", bytes(end_msg, "utf-8")
            )
            # 然后发送 ended 信号
            self.signals.runner_ended.emit(runner_id, ended)
        except Exception:
            pass

        proc = self._procs.pop(runner_id, None)
        self._buffers.pop(runner_id, None)
        self._cancel_requested.discard(runner_id)
        self._last_error.pop(runner_id, None)

        if proc is not None:
            try:
                proc.deleteLater()
            except Exception:
                pass
