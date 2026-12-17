import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from shared.layout import Layout
from shared.op_result import OpResult, err, ok

from .requirements import Install

PYPI = (
    ("-i", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("-i", "https://mirrors.cloud.tencent.com/pypi/simple"),
    ("-i", "https://repo.huaweicloud.com/repository/pypi/simple"),
    ("-i", "https://mirrors.aliyun.com/pypi/simple"),
    ("-i", "https://pypi.org/simple"),
)
TORCH = (
    ("-i", "https://mirrors.nju.edu.cn/pytorch/whl/"),
    ("-i", "https://mirror.sjtu.edu.cn/pytorch-wheels/"),
    ("-f", "https://mirrors.aliyun.com/pytorch-wheels/"),
    ("-i", "https://download.pytorch.org/whl/"),
)
DISTRIBUTIONS = """
import json, importlib.metadata as md
print(json.dumps([d.name.lower().replace('_', '-') for d in md.distributions() if d.name]))
"""


def portable_env(layout: Layout):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("PIP_", "PYTHON"))
    }
    env.update(
        TEMP=str(layout.temp),
        TMP=str(layout.temp),
        TMPDIR=str(layout.temp),
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_NO_INPUT="1",
    )
    return env


@dataclass
class Runner:
    layout: Layout
    mirrors: bool
    notify: Callable

    def query(self, exe: Path, script: str, timeout=30) -> OpResult:
        cmd = [str(exe), "-c", script]
        try:
            proc = subprocess.run(
                cmd,
                check=False,
                cwd=self.layout.root,
                env=portable_env(self.layout),
                timeout=timeout,
                capture_output=True,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return err(
                "Python query failed", code="query", path=exe, error_raw=(cmd, exc)
            )
        if proc.returncode == 0:
            try:
                return ok(json.loads(proc.stdout))
            except ValueError as exc:
                return err(
                    "Invalid Python output",
                    code="query",
                    path=exe,
                    error_raw=(proc, exc),
                )
        return err("Python query failed", code="query", path=exe, error_raw=proc)

    def check_python(self, exe: Path, minor: int) -> OpResult:
        result = self.query(
            exe, "import sys,json,pip; print(json.dumps(list(sys.version_info[:2])))"
        )
        if not result.is_ok:
            return result
        if result.value != [3, minor]:
            return err(
                "Unexpected Python version",
                code="python_version",
                path=exe,
                version=f"3.{minor}",
                error_raw=result.value,
            )
        return ok()

    def pip(self, exe: Path, *args: str) -> OpResult:
        cmd = [str(exe), "-m", "pip", *args]
        self.notify("command", cmd=subprocess.list2cmdline(cmd))
        try:
            # Inherit real console handles for pip's live progress and the screen journal.
            proc = subprocess.run(
                cmd, check=False, cwd=self.layout.root, env=portable_env(self.layout)
            )
        except OSError as exc:
            return err(
                "Cannot run pip", code="pip_failed", path=exe, error_raw=(cmd, exc)
            )
        self.notify("exit_code", status=proc.returncode)
        if proc.returncode:
            return err("pip failed", code="pip_failed", path=exe, error_raw=proc)
        return ok()

    def install(self, exe: Path, step: Install, *flags: str) -> OpResult:
        if step.source == "ela":
            path = self.layout.assets / step.packages[0]
            return self.pip(exe, "install", "--no-index", str(path))
        sources = PYPI
        if step.source == "torch":
            build = step.packages[0].split("+")[1]
            sources = tuple((key, url + build) for key, url in TORCH)
        elif step.source == "nvidia":
            flags = (*flags, "--extra-index-url", "https://pypi.nvidia.com")
        if not self.mirrors:
            sources = sources[-1:]
        for index, source in enumerate(sources):
            if index:
                self.notify("retry", url=source[1])
            result = self.pip(
                exe,
                "install",
                *step.packages,
                *flags,
                "--no-warn-script-location",
                *source,
            )
            if result.is_ok:
                return result
            if index + 1 < len(sources):
                self.notify("diagnostic", failure=result)
        return result

    def uninstall(self, packages) -> OpResult:
        return self.pip(self.layout.inference, "uninstall", "-y", *packages)

    def installed(self) -> OpResult[set[str]]:
        result = self.query(self.layout.inference, DISTRIBUTIONS)
        if not result.is_ok:
            return result
        if not isinstance(result.value, list) or not all(
            isinstance(p, str) for p in result.value
        ):
            return err(
                "Invalid package metadata", code="metadata", error_raw=result.value
            )
        return ok(set(result.value))

    def runtime(self, step: Install) -> OpResult:
        before = self.installed()
        if not before.is_ok:
            return before
        removed = self.uninstall(step.conflicts)
        if not removed.is_ok:
            return removed
        after = self.installed()
        if not after.is_ok:
            return after
        remaining = after.value.intersection(step.conflicts)
        if remaining:
            return err(
                "Conflicting ONNX packages remain",
                code="conflicts",
                error_raw=remaining,
            )
        exe = self.layout.inference
        normal = self.install(exe, step)
        if not normal.is_ok or not before.value.intersection(step.conflicts):
            return normal
        # Conflict removal can delete files owned by the still-registered target.
        # Resolve dependencies above, then repair just this distribution.
        return self.install(exe, step, "--force-reinstall", "--no-deps")
