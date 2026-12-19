from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Layout:
    root: Path

    @classmethod
    def current(cls):
        root = Path(__file__).resolve().parents[2]
        return cls(root)  # 创建 Layout 对象

    @property
    def main(self):
        return self.root / "python/python.exe"

    @property
    def inference(self):
        return self.root / "python311/python.exe"

    @property
    def assets(self):
        return self.root / "src/assets"

    @property
    def version(self):
        return self.root / "src/version.json"

    @property
    def receipt(self):
        return self.root / "data/install_receipt.json"

    @property
    def temp(self):
        return self.root / "data/temp"
