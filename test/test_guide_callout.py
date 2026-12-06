"""GuideCallout 的离屏几何、阴影与关闭回归测试。

覆盖：
- 默认在目标右侧，空间不足时按下方、上方、左侧回退；
- 目标靠近顶部时优先右侧并纵向夹紧；
- 气泡和箭头不越界、不覆盖目标；
- 父控件 resize 后重新定位；
- 点 OK 关闭并发出 closed 信号；目标隐藏时关闭。

运行::

    python test/test_guide_callout.py
    # 或
    python -m pytest test/test_guide_callout.py -v
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QPushButton, QWidget

_app = QApplication.instance() or QApplication(sys.argv[:1])

from src.app.widgets.guide_callout import GuideCallout


class GuideCalloutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.parent = QWidget()
        self.parent.resize(800, 600)
        self.parent.show()
        QTest.qWait(30)

        self.target = QPushButton("Check", self.parent)
        self.target.setGeometry(120, 100, 60, 25)
        self.target.show()
        QTest.qWait(10)

        self.callout = GuideCallout(self.parent)

    def tearDown(self) -> None:
        try:
            self.callout.close()
        except RuntimeError:
            pass
        self.parent.close()
        self.parent.deleteLater()
        QTest.qWait(20)

    def _show_callout(self, message: str = "first line\nsecond line") -> None:
        shown = self.callout.show_for(self.target, message=message, ok_text="OK")
        self.assertTrue(shown)
        QTest.qWait(20)

    def _assert_inside_parent_and_clear_of_target(self) -> None:
        visual = self.callout.visual_geometry
        self.assertTrue(self.parent.rect().contains(visual))
        self.assertFalse(visual.intersects(self.target.geometry()))
        self.assertGreater(self.callout.bubble_geometry.width(), 0)
        self.assertGreater(self.callout.bubble_geometry.height(), 0)
        self.assertIsNotNone(self.callout._bubble.graphicsEffect())
        self.assertIsNotNone(self.callout._arrow_overlay.graphicsEffect())

    def test_prefers_right_of_target(self) -> None:
        self._show_callout()

        self.assertTrue(self.callout.isVisible())
        self.assertEqual(self.callout.arrow_side, "left")
        self._assert_inside_parent_and_clear_of_target()

    def test_right_side_stays_when_target_near_top(self) -> None:
        """目标靠近顶部时仍优先放右侧，只把气泡纵向夹紧。"""
        self.parent.resize(800, 600)
        self.target.setGeometry(120, 10, 60, 25)
        QTest.qWait(20)
        self._show_callout()

        self.assertEqual(self.callout.arrow_side, "left")
        self._assert_inside_parent_and_clear_of_target()

    def test_falls_below_when_right_has_no_space(self) -> None:
        self.parent.resize(400, 600)
        QTest.qWait(20)
        self._show_callout()

        self.assertEqual(self.callout.arrow_side, "top")
        self._assert_inside_parent_and_clear_of_target()

    def test_falls_above_when_below_has_no_space(self) -> None:
        self.parent.resize(400, 300)
        self.target.setGeometry(150, 250, 60, 25)
        QTest.qWait(20)
        self._show_callout()

        self.assertEqual(self.callout.arrow_side, "bottom")
        self._assert_inside_parent_and_clear_of_target()

    def test_falls_left_when_vertical_and_right_have_no_space(self) -> None:
        self.parent.resize(800, 140)
        self.target.setGeometry(600, 50, 60, 25)
        QTest.qWait(20)
        self._show_callout()

        self.assertEqual(self.callout.arrow_side, "right")
        self._assert_inside_parent_and_clear_of_target()

    def test_repositions_after_parent_resize(self) -> None:
        self._show_callout()
        self.assertEqual(self.callout.arrow_side, "left")

        self.parent.resize(400, 600)
        QTest.qWait(40)

        self.assertTrue(self.callout.isVisible())
        self.assertEqual(self.callout.arrow_side, "top")
        self._assert_inside_parent_and_clear_of_target()

    def test_ok_closes_and_emits_closed(self) -> None:
        self._show_callout()
        spy = QSignalSpy(self.callout.closed)

        self.callout._ok_button.click()
        QTest.qWait(20)

        self.assertEqual(len(spy), 1)
        self.assertFalse(self.callout.isVisible())

    def test_closes_when_target_hidden(self) -> None:
        self._show_callout()

        self.target.hide()
        QTest.qWait(20)

        self.assertFalse(self.callout.isVisible())


if __name__ == "__main__":
    unittest.main(verbosity=2)
