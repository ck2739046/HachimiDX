import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from shared.layout import Layout
from shared.op_result import OpResult, err, ok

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
DISTRIBUTIONS = """
import importlib.metadata as md
import json

names = []
for distribution in md.distributions():
    name = distribution.name
    if name:
        formatted_name = name.lower().replace("_", "-")
        names.append(formatted_name)

print(json.dumps(names))
"""


def _normalize_package_name(name: str) -> str:
    """与 DISTRIBUTIONS 输出的包名格式保持一致。"""
    return name.strip().lower().replace("_", "-")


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
    enable_mirrors: bool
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

    def run_pip(self, exe: Path, *args: str) -> OpResult[None]:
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

    def install(self, exe: Path, step: Install, *flags: str) -> OpResult[None]:

        # 特例: elawidgettools 从本地安装
        if step.source == "ela":
            path = self.layout.assets / step.packages[0]
            return self.run_pip(
                exe, "install", "--no-index", str(path)
            )  # no-index 避免 pip 去 PyPI 查询依赖

        sources = PYPI_MIRRORS

        # 特例: torch 需要指定额外的源
        if step.source == "torch":
            # 获取具体 build: cpu/cu118/cu130
            build = step.packages[0].split("+")[1]
            # 将 build 拼接到镜像源的 URL 上
            sources = tuple((key, url + build) for key, url in TORCH_MIRRORS)

        # 特例: nvidia 需要指定额外的源
        elif step.source == "nvidia":
            flags = (*flags, "--extra-index-url", "https://pypi.nvidia.com")

        # 最后一个源固定是官方源
        if not self.enable_mirrors:
            sources = sources[-1:]

        for index, source in enumerate(sources):
            # 第二次循环开始，打印 retry 提示
            if index > 0:
                self.notify("retry", url=source[1])
            # fmt: off
            result = self.run_pip(
                exe,                          # python.exe
                "install",
                *step.packages,               # 要安装的库
                *flags,                       # 额外的 pip 参数
                "--no-warn-script-location",  # 避免 pip 打印脚本位置警告
                *source,                      # 指定 PyPI 源
            )
            # fmt: on
            if result.is_ok:
                return result
            # 某次安装失败后，如果后面还有备选源，立刻打印本次失败诊断
            # 如果是最后一个源，就不在这里打印
            # 因为上层会在最终失败时打印诊断，避免重复打印
            if index < len(sources) - 1:
                self.notify("diagnostic", failure=result)
        return result

    def uninstall(self, packages) -> OpResult[None]:
        return self.run_pip(self.layout.inference, "uninstall", "-y", *packages)

    def get_installed_pkgs(self) -> OpResult[set[str]]:
        # 获取已安装的包列表
        result = self.query(self.layout.inference, DISTRIBUTIONS)
        if not result.is_ok:
            return result
        installed_pkg_list = result.value
        # 校验返回值类型，确保是字符串列表
        if not isinstance(installed_pkg_list, list) or not all(
            isinstance(p, str) for p in installed_pkg_list
        ):
            return err(
                "Invalid package metadata",
                code="metadata",
                error_raw=installed_pkg_list,
            )
        # 转为 set，方便后续做集合运算
        return ok(set(installed_pkg_list))

    def install_with_conflicts(self, step: Install) -> OpResult[None]:
        """存在冲突时一并卸载已安装的目标包，确认清理完成后普通安装。"""
        # 卸载前，先获取当前已安装的包集合
        result = self.get_installed_pkgs()
        if not result.is_ok:
            return result
        before = result.value
        # 规范化冲突包名 (假设 conflicts 本身不带版本号)
        normalized_conflicts = {
            _normalize_package_name(name) for name in step.conflicts
        }
        # 如果有冲突包当前已安装，需要卸载掉
        to_remove = before.intersection(normalized_conflicts)
        if to_remove:
            # 三个 ONNX Runtime 发行包共享 onnxruntime/ 目录
            # 卸载冲突包可能删除目标包的文件，但目标包的发行记录仍然存在
            # 导致 pip 认为目标包已经满足要求
            # onnx 推荐的做法是卸载掉所有 ONNX Runtime 发行包，确保干净安装
            normalized_targets = {
                _normalize_package_name(package.partition("==")[0])
                for package in step.packages
            }
            # 如果有目标包当前已安装，也一并卸载掉，确保干净安装
            to_remove.update(before.intersection(normalized_targets))
            # 执行卸载
            result = self.uninstall(sorted(to_remove))
            if not result.is_ok:
                return result
            # 卸载后，再次获取已安装的包集合
            result = self.get_installed_pkgs()
            if not result.is_ok:
                return result
            after = result.value
            # 检查卸载后，冲突包和目标包是否都已被清理掉
            # after ∩ (conflicts ∪ targets)
            remaining = after.intersection(normalized_conflicts | normalized_targets)
            if remaining:
                return err(
                    "Packages remain after uninstall",
                    code="conflicts",
                    error_raw=remaining,
                )
        # 正常安装目标包
        return self.install(self.layout.inference, step)
