from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    name: str
    supported: bool
