from dataclasses import dataclass
from pathlib import Path
from typing import Self


@dataclass(frozen=True)
class Layout:
    root: Path

    @classmethod
    def current(cls) -> Self:
        # <软件根目录>/src/shared/layout.py
        root = Path(__file__).resolve().parents[2]
        return cls(root)  # 创建 Layout 对象

    @property
    def main_python_exe(self) -> Path:
        return self.root / "python/python.exe"

    @property
    def inference_python_exe(self) -> Path:
        return self.root / "python311/python.exe"

    @property
    def assets(self) -> Path:
        return self.root / "src/assets"

    @property
    def main_icon(self) -> Path:
        return self.assets / "icons/main.ico"

    @property
    def version(self) -> Path:
        return self.root / "src/version.json"

    @property
    def install_log(self) -> Path:
        return self.root / "data/logs/install_log.txt"

    @property
    def receipt(self) -> Path:
        return self.root / "data/install_receipt.json"

    @property
    def temp(self) -> Path:
        return self.root / "data/temp"
