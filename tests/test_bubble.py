import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from lulu_pet.bubble import BubbleWidget


class BubbleWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_bubble_does_not_use_widget_shadow_effect(self):
        bubble = BubbleWidget()
        try:
            self.assertIsNone(bubble.graphicsEffect())
        finally:
            bubble.close()

    def test_bubble_uses_frameless_window_without_native_tooltip_shadow(self):
        bubble = BubbleWidget()
        try:
            flags = bubble.windowFlags()
            window_type = flags & Qt.WindowType_Mask

            self.assertEqual(window_type, Qt.Tool)
            self.assertTrue(flags & Qt.FramelessWindowHint)
            self.assertTrue(flags & Qt.NoDropShadowWindowHint)
        finally:
            bubble.close()

    def test_bubble_applies_shape_mask_after_message(self):
        anchor = BubbleWidget()
        bubble = BubbleWidget()
        try:
            anchor.resize(120, 120)
            anchor.show()
            bubble.show_message("shouting辛苦啦，先让噜噜等一下。", anchor)

            self.assertFalse(bubble.mask().isEmpty())
        finally:
            bubble.close()
            anchor.close()

    def test_closable_bubble_keeps_ten_seconds_and_hides_on_close_click(self):
        anchor = BubbleWidget()
        bubble = BubbleWidget()
        try:
            anchor.resize(120, 120)
            anchor.show()
            bubble.show_message("「小明」对你说：晚上好呀", anchor, duration_ms=10000, closable=True)
            self.assertEqual(bubble._timer.interval(), 10000)
            self.assertTrue(bubble._timer.isActive())
            self.assertTrue(bubble.close_button.isVisible())
            self.assertEqual(bubble.close_button.text(), "\u00d7")

            bubble.close_button.click()
            self.assertFalse(bubble.isVisible())
        finally:
            bubble.close()
            anchor.close()

    def test_default_bubble_has_no_close_button(self):
        anchor = BubbleWidget()
        bubble = BubbleWidget()
        try:
            anchor.resize(120, 120)
            anchor.show()
            bubble.show_message("普通提示", anchor)
            self.assertEqual(bubble._timer.interval(), 2600)
            self.assertFalse(bubble.close_button.isVisible())
        finally:
            bubble.close()
            anchor.close()

    def test_bubble_tail_connects_to_body_without_center_gap(self):
        bubble = BubbleWidget()
        try:
            bubble.resize(240, 92)
            body = bubble._body_rect()
            path = bubble._bubble_path(body)
            tail_join = QPointF(body.center().x(), body.bottom() + 1)

            self.assertTrue(path.contains(tail_join))
        finally:
            bubble.close()


if __name__ == "__main__":
    unittest.main()
