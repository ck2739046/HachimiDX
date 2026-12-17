from dataclasses import dataclass
from enum import StrEnum

from shared.op_result import Issue, OpResult
from shared.receipt import Backend

from ..hardware.nvidia import GPU


class Build(StrEnum):
    CPU = "cpu"
    CU118 = "cu118"
    CU130 = "cu130"


@dataclass(frozen=True)
class Choice:
    backend: Backend
    build: Build


@dataclass(frozen=True)
class Candidate:
    name: str
    build: Build | None
    reason: Issue | None = None
    gpu: GPU | None = None


@dataclass(frozen=True)
class Report:
    backend: Backend
    devices: tuple[Candidate, ...]
    failure: OpResult | None = None

    @property
    def groups(self) -> dict[Build, list[Candidate]]:
        groups = {}
        for device in self.devices:
            if device.build is not None:
                groups.setdefault(device.build, []).append(device)
        return groups
