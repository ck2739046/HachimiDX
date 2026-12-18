from dataclasses import dataclass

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
    mirrors: bool
    main: tuple[Install, ...]
    inference: tuple[Install, ...]
    choice: Choice | None
    uninstall: tuple[str, ...] = ()

    @property
    def legacy(self):
        return self.choice == Choice(Backend.TRT, Build.CU118)

    @property
    def dml(self):
        return self.choice is not None and self.choice.backend == Backend.DML

    @property
    def include_preferences(self):
        return not self.uninstall


def make_plan(
    edition: str, action: str, mirrors: bool, choice: Choice | None
) -> OpResult[Plan]:
    edition_key = edition.lower()
    lite = edition_key == "lite"
    main = (Install(MAIN if lite else (*MAIN, OPENCV)), Install((ELA,), "ela"))
    if lite:
        return ok(Plan(mirrors, main, (), None))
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
    cuda = choice.backend in (Backend.TRT, Backend.CUDA)
    if cuda != (choice.build in (Build.CU118, Build.CU130)):
        return err(
            "Incompatible backend and build", code="invalid_plan", error_raw=choice
        )
    reinstall = action == "reinstall"
    return ok(
        Plan(
            mirrors,
            () if reinstall else main,
            inference_packages(choice),
            choice,
            REMOVE if reinstall else (),
        )
    )
