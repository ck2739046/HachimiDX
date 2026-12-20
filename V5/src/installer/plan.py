from dataclasses import dataclass
from typing import Literal

from shared.op_result import OpResult, err, ok
from shared.receipt import Backend

from .backends.models import Build, Choice
from .packages.requirements import (
    ELA,
    MAIN,
    OPENCV,
    REMOVE,
    Install,
    inference_packages,
)


@dataclass(frozen=True)
class Plan:
    """main 和 inference 分别是两套解释器的安装步骤，空元组表示跳过。"""

    mode: Literal["lite", "install", "reinstall"]
    mirrors: bool
    main: tuple[Install, ...]
    inference: tuple[Install, ...]
    choice: Choice | None

    @property
    def is_lite(self) -> bool:
        return self.mode == "lite"

    @property
    def is_reinstall(self) -> bool:
        return self.mode == "reinstall"

    @property
    def uninstall(self) -> tuple[str, ...]:
        # 只有重装后端会先卸载旧包，此时不覆盖用户的语言和编码器。
        return REMOVE if self.is_reinstall else ()

    @property
    def legacy(self) -> bool:
        return self.choice == Choice(Backend.TRT, Build.CU118)

    @property
    def dml(self) -> bool:
        return self.choice is not None and self.choice.backend == Backend.DML


def make_plan(
    edition: str, action: str | None, mirrors: bool, choice: Choice | None
) -> OpResult[Plan]:
    """只根据用户选择安排步骤。真正执行前再检查文件和解释器。"""
    edition_key = edition.lower()
    install_ela = Install(packages=(ELA,), source="ela")

    # Lite 即使收到 reinstall 参数，也只安装主环境和本地 Ela。
    if edition_key == "lite":
        main_steps = (Install(MAIN), install_ela)
        plan = Plan(
            mode="lite", mirrors=mirrors, main=main_steps, inference=(), choice=None
        )
        return ok(plan)

    # Full 必须先选定后端及其对应的依赖组合。
    if (
        edition_key != "full"
        or action not in ("install", "reinstall")
        or choice is None
        or choice.backend not in Backend
        or choice.build not in Build
    ):
        return err(
            "Invalid installation selection",
            code="invalid_plan",
            error_raw=(edition, action, choice),
        )

    requires_cuda = choice.backend in (Backend.TRT, Backend.CUDA)
    is_cuda_build = choice.build in (Build.CU118, Build.CU130)
    if requires_cuda != is_cuda_build:
        return err(
            "Incompatible backend and build", code="invalid_plan", error_raw=choice
        )

    if action == "reinstall":
        # 只替换推理环境中的后端，主程序依赖保持原样。
        main_steps = ()
    else:
        main_packages = (*MAIN, OPENCV)
        main_steps = (Install(main_packages), install_ela)

    plan = Plan(
        mode=action,
        mirrors=mirrors,
        main=main_steps,
        inference=inference_packages(choice),
        choice=choice,
    )
    return ok(plan)
