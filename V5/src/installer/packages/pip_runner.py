import json
import os
import subprocess
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from shared.layout import Layout
from shared.op_result import OpResult, err, ok

from ..backends.models import Build
from .requirements import Install

# 最后一个源固定是官方源
PYPI_MIRRORS = (
    ("-i", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("-i", "https://mirrors.cloud.tencent.com/pypi/simple"),
    ("-i", "https://repo.huaweicloud.com/repository/pypi/simple"),
    ("-i", "https://mirrors.aliyun.com/pypi/simple"),
    ("-i", "https://pypi.org/simple"),
)
# 最后一个源固定是官方源
TORCH_MIRRORS = (
    ("-i", "https://mirrors.nju.edu.cn/pytorch/whl/"),
    ("-i", "https://mirror.sjtu.edu.cn/pytorch-wheels/"),
    ("-f", "https://mirrors.aliyun.com/pytorch-wheels/"),
    ("-i", "https://download.pytorch.org/whl/"),
)

# 下面两段代码在目标解释器里运行。标准输出只写 JSON，交给 query() 解析。
PYTHON_VERSION = """
import json
import sys
import pip

version = list(sys.version_info[:2])
print(json.dumps(version))
"""

DISTRIBUTIONS = """
import importlib.metadata as md
import json

names = []
for distribution in md.distributions():
    name = distribution.name
    if name:
        names.append(name)

print(json.dumps(names))
"""


def _normalize_package_name(name: str) -> str:
    """与 DISTRIBUTIONS 输出的包名格式保持一致。"""
    return name.strip().lower().replace("_", "-")


def portable_env(layout: Layout) -> dict[str, str]:
    """只修改子进程的环境，避免系统设置影响目标解释器和 pip 下载源。"""
    env = {}
    for key, value in os.environ.items():
        if key.upper().startswith(("PIP_", "PYTHON")):
            continue
        env[key] = value

    # 临时文件留在软件目录。pip 缓存由目标解释器的 sitecustomize.py 指定。
    temp_dir = str(layout.temp)
    env.update(
        TEMP=temp_dir,
        TMP=temp_dir,
        TMPDIR=temp_dir,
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
    notify: Callable

    def query(self, exe: Path, script: str, timeout: int = 30) -> OpResult[object]:
        """在指定环境中查询信息，具体返回值的类型由调用者校验。"""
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
                "Python query failed",
                code="python.environment.query_failed",
                path=exe,
                error_raw=(cmd, exc),
            )
        if proc.returncode != 0:
            return err(
                "Python query failed",
                code="python.environment.query_failed",
                path=exe,
                error_raw=proc,
            )

        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            return err(
                "Invalid Python output",
                code="python.environment.query_failed",
                path=exe,
                error_raw=(proc, exc),
            )
        return ok(data)

    def check_python(self, exe: Path, minor: int) -> OpResult[None]:
        # 同时确认 pip 可以导入，避免清理旧后端后才发现解释器不可用。
        result = self.query(exe, PYTHON_VERSION)
        if not result.is_ok:
            return result
        if result.value != [3, minor]:
            return err(
                "Unexpected Python version",
                code="python.environment.version_mismatch",
                path=exe,
                version=f"3.{minor}",
                error_raw=result.value,
            )
        return ok()

    def _forward_pip_stderr(self, read_fd: int) -> None:
        with os.fdopen(read_fd, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                self.notify("event.pip.stderr", line=line)

    def run_pip(
        self, exe: Path, *args: str, failure_code: str = "pip.install.failed"
    ) -> OpResult[None]:
        cmd = [str(exe), "-m", "pip", *args]
        display_command = subprocess.list2cmdline(cmd)
        self.notify("pip.command.display", cmd=display_command)
        try:
            # stdout 直连控制台，保留 pip 的实时进度。单独转发 stderr，
            # 让 CLI 在错误前分段，Ctrl+C 时也要读完 pip 最后的取消提示。
            with ThreadPoolExecutor(max_workers=1) as pool:
                read_fd, write_fd = os.pipe()
                with os.fdopen(write_fd, "wb") as stderr:
                    reader = pool.submit(self._forward_pip_stderr, read_fd)
                    proc = subprocess.run(
                        cmd,
                        check=False,
                        cwd=self.layout.root,
                        env=portable_env(self.layout),
                        stderr=stderr,
                    )
                reader.result()
        except OSError as exc:
            return err(
                "Cannot run pip",
                code="pip.command.execution_failed",
                path=exe,
                error_raw=(cmd, exc),
            )
        if proc.returncode != 0:
            # 失败是否会中止安装由调用方决定。进程未启动时没有返回码。
            return err(
                "pip failed", code=failure_code, status=proc.returncode, error_raw=proc
            )
        return ok()

    def install(
        self, exe: Path, step: Install, *, mirrors: bool, upgrade: bool = False
    ) -> OpResult[None]:
        # 清理只在首次安装前执行，切换镜像时不重复卸载。
        if step.conflicts:
            result = self._clear_conflicts(exe, step)
            if not result.is_ok:
                return result

        if upgrade:
            flags = ("--upgrade",)
            failure_code = "pip.upgrade.failed"
            success_code = "pip.upgrade.success"
            retry_code = "pip.upgrade.retry_mirror"
        else:
            flags = ()
            failure_code = "pip.install.failed"
            success_code = step.success_code
            retry_code = "pip.install.retry_mirror"

        sources = PYPI_MIRRORS

        # 特例: Torch 使用独立的 wheel 索引
        if isinstance(step.source, Build):
            # 获取具体 build: cpu/cu118/cu130
            build = step.source.value
            # 将 build 拼接到镜像源的 URL 上
            sources = tuple((key, url + build) for key, url in TORCH_MIRRORS)

        # 特例: nvidia 需要指定额外的源
        elif step.source == "nvidia":
            flags = (*flags, "--extra-index-url", "https://pypi.nvidia.com")

        # 最后一个源固定是官方源
        if not mirrors:
            sources = sources[-1:]

        for index, source in enumerate(sources):
            # fmt: off
            result = self.run_pip(
                exe,                          # python.exe
                "install",
                *step.packages,               # 要安装的库
                *flags,                       # 额外的 pip 参数
                "--no-warn-script-location",  # 避免 pip 打印脚本位置警告
                *source,                      # 指定 PyPI 源
                failure_code=failure_code,
            )
            # fmt: on
            if result.is_ok:
                if isinstance(step.source, Build):
                    self.notify(success_code, build=step.source.value)
                else:
                    self.notify(success_code)
                return result
            # 最后一次失败交给上层决定是中止安装还是继续。
            if index < len(sources) - 1:
                next_url = sources[index + 1][1]
                self.notify(retry_code, url=next_url, failure=result)
        return result

    def uninstall(
        self, exe: Path, packages: Iterable[str], *, conflicts: bool = False
    ) -> OpResult[None]:
        failure_code = (
            "pip.conflicts.uninstall_failed" if conflicts else "pip.uninstall.failed"
        )
        return self.run_pip(
            exe,
            "uninstall",
            "-y",
            *packages,
            failure_code=failure_code,
        )

    def get_installed_pkgs(self, exe: Path) -> OpResult[set[str]]:
        # 获取已安装的包列表
        result = self.query(exe, DISTRIBUTIONS)
        if not result.is_ok:
            return result
        installed_pkg_list = result.value
        # 校验返回值类型，确保是字符串列表
        if not isinstance(installed_pkg_list, list) or not all(
            isinstance(name, str) for name in installed_pkg_list
        ):
            return err(
                "Invalid package metadata",
                code="pip.metadata.invalid_package_list",
                error_raw=installed_pkg_list,
            )
        # 转为 set，方便后续做集合运算
        installed_names = {_normalize_package_name(name) for name in installed_pkg_list}
        return ok(installed_names)

    def _clear_conflicts(self, exe: Path, step: Install) -> OpResult[None]:
        """有冲突时一并卸载已安装的目标包，并在同一解释器中复查。"""

        # 卸载前，先获取当前已安装的包集合
        result = self.get_installed_pkgs(exe)
        if not result.is_ok:
            return result
        before = result.value

        # 规范化冲突包名 (假设 conflicts 本身不带版本号)
        conflicts = {_normalize_package_name(name) for name in step.conflicts}
        # 如果有冲突包当前已安装，需要卸载掉
        to_remove = before.intersection(conflicts)
        if not to_remove:
            return ok()

        # 三个 ONNX Runtime 发行包共享 onnxruntime/ 目录
        # 卸载冲突包可能删除目标包的文件，但目标包的发行记录仍然存在
        # 导致 pip 误判目标包已安装
        # onnx 推荐的做法是卸载掉所有 ONNX Runtime 发行包，确保干净安装
        targets = {
            _normalize_package_name(package.partition("==")[0])
            for package in step.packages
        }
        # 如果有目标包当前已安装，也一并卸载掉，确保干净安装
        to_remove.update(before.intersection(targets))
        # 执行卸载
        result = self.uninstall(exe, sorted(to_remove), conflicts=True)
        if not result.is_ok:
            return result

        # 卸载后，再次获取已安装的包集合
        result = self.get_installed_pkgs(exe)
        if not result.is_ok:
            return result
        after = result.value
        # 检查卸载后，冲突包和目标包是否都已被清理掉
        # after ∩ (conflicts ∪ targets)
        remaining = after.intersection(conflicts | targets)
        if remaining:
            return err(
                "Packages remain after uninstall",
                code="pip.conflicts.packages_remaining",
                error_raw=remaining,
            )
        self.notify("pip.conflicts.cleanup_success")

        return ok()
