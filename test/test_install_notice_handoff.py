"""AllServices 模型设置提醒的一次性交接测试。

验证提醒标志“取一次就清空”的内存语义。

运行::

    python test/test_install_notice_handoff.py
    # 或
    python -m pytest test/test_install_notice_handoff.py -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.services import AllServices


class InstallNoticeHandoffTest(unittest.TestCase):
    def setUp(self) -> None:
        AllServices._pending_model_setup_notice = False

    def tearDown(self) -> None:
        AllServices._pending_model_setup_notice = False

    def test_starts_empty(self) -> None:
        self.assertFalse(AllServices.take_pending_model_setup_notice())

    def test_take_once_then_clear(self) -> None:
        AllServices._pending_model_setup_notice = True

        self.assertTrue(AllServices.take_pending_model_setup_notice())
        self.assertFalse(AllServices.take_pending_model_setup_notice())


if __name__ == "__main__":
    unittest.main(verbosity=2)
