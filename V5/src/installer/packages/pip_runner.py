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

# 两份列表都按尝试顺序排列，最后一项是关闭镜像时使用的官方源。
PYPI_MIRRORS = (
    ("-i", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("-i", "https://mirrors.cloud.tencent.com/pypi/simple"),
    ("-i", "https://repo.huaweicloud.com/repository/pypi/simple"),
    ("-i", "https://mirrors.aliyun.com/pypi/simple"),
    ("-i", "https://pypi.org/simple"),
)
# PyTorch 的下载地址还要拼上 cpu、cu118 或 cu130。-f 指向 wheel 列表页。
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
    mirrors: bool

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
        self, exe: Path, step: Install, *, upgrade: bool = False
    ) -> OpResult[None]:
        # 清理只在首次安装前执行，切换镜像时不重复卸载。
        if step.conflicts:
            cleanup_result = self._clear_conflicts(exe, step)
            if not cleanup_result.is_ok:
                return cleanup_result

        if upgrade:
            flags = ("--upgrade",)
            failure_code = "pip.upgrade.failed"
            retry_code = "pip.upgrade.retry_mirror"
        else:
            flags = ()
            failure_code = "pip.install.failed"
            retry_code = "pip.install.retry_mirror"

        # Torch 使用独立的 wheel 索引。NVIDIA 包仍从 PyPI 查询，额外添加官方源。
        sources = PYPI_MIRRORS
        if isinstance(step.source, Build):
            build = step.source.value
            sources = tuple((flag, url + build) for flag, url in TORCH_MIRRORS)
        elif step.source == "nvidia":
            flags = (*flags, "--extra-index-url", "https://pypi.nvidia.com")

        # 禁用镜像时仅尝试官方源，启用时逐个尝试直到成功。
        if not self.mirrors:
            sources = sources[-1:]

        for index, source in enumerate(sources):
            # fmt: off
            install_result = self.run_pip(
                exe,                          # python.exe
                "install",
                *step.packages,               # 要安装的库
                *flags,                       # 额外的 pip 参数
                "--no-warn-script-location",  # 避免 pip 打印脚本位置警告
                *source,                      # 当前源的选项和 URL
                failure_code=failure_code,
            )
            # fmt: on
            if install_result.is_ok:
                if isinstance(step.source, Build):
                    self.notify(step.success_code, build=step.source.value)
                else:
                    self.notify(step.success_code)
                return install_result

            # 有下一个源时才提示重试。最后一次失败交给调用方决定是否中止安装。
            next_index = index + 1
            if next_index < len(sources):
                _, next_url = sources[next_index]
                self.notify(retry_code, url=next_url, failure=install_result)
        return install_result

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

        installed_result = self.get_installed_pkgs(exe)
        if not installed_result.is_ok:
            return installed_result
        installed = installed_result.value

        # 没有互斥包时保留已安装的目标包，交给 pip 自行判断是否需要更新。
        conflicts = {_normalize_package_name(name) for name in step.conflicts}
        to_remove = installed.intersection(conflicts)
        if not to_remove:
            return ok()

        # 三个 ONNX Runtime 发行包共用 onnxruntime/ 目录。只卸载冲突包可能
        # 删掉目标包的文件却留下安装记录，导致 pip 误判目标包已安装。
        targets = set()
        for package in step.packages:
            package_name = package.partition("==")[0]
            targets.add(_normalize_package_name(package_name))
        to_remove.update(installed.intersection(targets))

        uninstall_result = self.uninstall(exe, sorted(to_remove), conflicts=True)
        if not uninstall_result.is_ok:
            return uninstall_result

        # 在同一解释器中复查所有互斥包和目标包，确认清理干净后才能继续安装。
        recheck_result = self.get_installed_pkgs(exe)
        if not recheck_result.is_ok:
            return recheck_result
        remaining = recheck_result.value.intersection(conflicts | targets)
        if remaining:
            return err(
                "Packages remain after uninstall",
                code="pip.conflicts.packages_remaining",
                error_raw=remaining,
            )
        self.notify("pip.conflicts.cleanup_success")

        return ok()
