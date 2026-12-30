import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from lulu_pet.assets import AssetManager
from lulu_pet.care import FOODS, CareEngine, CareState, CareStore
from lulu_pet.care_panel import CarePanel
from lulu_pet.controller import PetController
from lulu_pet.models import PetSettings
from lulu_pet.pet_window import PetWindow
from lulu_pet.tray import TrayController


class FakeMouseEvent:
    def __init__(self, button):
        self._button = button
        self.accepted = False

    def button(self):
        return self._button

    def accept(self):
        self.accepted = True


class FakeBubble:
    def __init__(self):
        self.messages = []

    def show_message(self, text, anchor, duration_ms=2600, **kwargs):
        self.messages.append(text)

    def hide(self):
        pass


def make_settings() -> PetSettings:
    return PetSettings(
        window_size=(220, 180),
        always_on_top=True,
        speech_interval_seconds=45,
        edge_snap=True,
        autostart=False,
        motion_speed_percent=100,
    )


def make_window(tmp: str, store: CareStore | None = None):
    store = store or CareStore(Path(tmp) / "care_state.json")
    window = PetWindow(PetController(AssetManager(None)), make_settings(), care_store=store)
    window._bubble = FakeBubble()
    return window, store


class CareWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_menus_contain_care_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            tray = TrayController(window)
            try:
                menu_texts = [action.text() for action in window.context_menu().actions()]
                tray_texts = [action.text() for action in tray.tray.contextMenu().actions()]
                self.assertIn("照顾噜噜", menu_texts)
                self.assertIn("照顾噜噜", tray_texts)
            finally:
                tray.hide()
                window.close()

    def test_feed_plays_eat_sequence_then_returns_to_care_idle(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, store = make_window(tmp)
            try:
                self.assertTrue(window.start_care_action("feed", "fish"))
                self.assertEqual(window._care_action, "eat_fish")
                self.assertFalse(window._care_pixmap.isNull())
                self.assertTrue(window._care_form_active)
                self.assertEqual(window.care.snapshot()["hunger"], 100)
                self.assertEqual(window.care.snapshot()["bond"], 1)

                for _ in range(40):
                    window._advance_care_action()

                self.assertIsNone(window._care_action)
                self.assertEqual(window._character_key, "care_idle")
                self.assertEqual(window._character_assets["care_idle"].name, "lulu_care_idle.gif")
                saved = store.load()
                self.assertEqual(saved.snapshot()["bond"], 1)
                self.assertIn("feed", saved.state.last_actions)
            finally:
                window.close()

    def test_feed_cooldown_and_busy_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                self.assertTrue(window.start_care_action("feed", "fish"))
                # 动作播放中不能再触发别的互动
                self.assertFalse(window.start_care_action("play"))
                for _ in range(40):
                    window._advance_care_action()
                # 喂食冷却中，提示信息给出剩余秒数
                self.assertFalse(window.start_care_action("feed", "cake"))
                self.assertTrue(any("冷却" in text for text in window._bubble.messages))
            finally:
                window.close()

    def test_level_up_triggers_celebrate_and_particles(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.care.state = CareState.fresh()
                window.care.state.bond = 44.0
                self.assertTrue(window.start_care_action("wipe"))
                for _ in range(40):
                    window._advance_care_action()

                self.assertEqual(window._care_action, "celebrate")
                self.assertTrue(window._particles)
                self.assertEqual(window.care.level_info(), (3, "亲近"))

                for _ in range(40):
                    window._advance_care_action()

                self.assertIsNone(window._care_action)
                self.assertEqual(window._character_key, "care_idle")
                self.assertTrue(any("升级" in text for text in window._bubble.messages))
            finally:
                window.close()

    def test_sleep_loops_until_clicked(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.open_care_panel()
                self.assertTrue(window.start_care_action("sleep"))
                self.assertTrue(window._care_sleeping)
                for _ in range(45):
                    window._advance_care_action()

                self.assertEqual(window._care_action, "sleep")
                self.assertEqual(window._care_frame_index, 5)

                window.mouseReleaseEvent(FakeMouseEvent(Qt.LeftButton))
                self.assertFalse(window._care_sleeping)
                self.assertIsNone(window._care_action)
                self.assertEqual(window._character_key, "care_idle")
                self.assertEqual(window.care.snapshot()["bond"], 1)
            finally:
                window.close()

    def test_check_status_opens_panel_and_locks_buttons_while_playing(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                self.assertTrue(window.start_care_action("check_status"))
                panel = window._care_panel
                self.assertIsNotNone(panel)
                self.assertTrue(panel.isVisible())
                self.assertEqual(panel.level_label.text(), "Lv.1 初识")
                self.assertEqual(panel._stat_values["hunger"].text(), "80")
                self.assertEqual(panel._stat_values["bond"].text(), "0")
                self.assertFalse(panel._action_buttons["bath"].isEnabled())

                for _ in range(40):
                    window._advance_care_action()

                self.assertIsNone(window._care_action)
                self.assertTrue(panel._action_buttons["bath"].isEnabled())
                self.assertTrue(any("饱食 80" in text for text in window._bubble.messages))
            finally:
                window.close()

    def test_bath_shows_bubble_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.start_care_action("bath")
                self.assertEqual(window._care_action, "bath")
                self.assertEqual(len(window._bubble_frames), 6)
                window._advance_care_action()
                self.assertEqual(window._care_frame_index, 1)
            finally:
                window.close()

    def test_drag_leaves_care_form_and_stops_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.start_care_action("bath")
                self.assertTrue(window._care_form_active)
                window._leave_care_form()
                self.assertFalse(window._care_form_active)
                self.assertIsNone(window._care_action)
                self.assertEqual(window._character_key, "body")
            finally:
                window.close()

    def test_badge_paints_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.care.state = CareState(hunger=50.0, clean=5.0, mood=50.0, energy=50.0, bond=0.0)
                self.assertEqual(window.care.badge(), "dirty")
                pixmap = window.grab()
                self.assertFalse(pixmap.isNull())
            finally:
                window.close()

    def test_care_state_persists_across_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CareStore(Path(tmp) / "care_state.json")
            first, _ = make_window(tmp, store=store)
            try:
                first.start_care_action("feed", "coffee")
                for _ in range(40):
                    first._advance_care_action()
            finally:
                first.close()

            second, _ = make_window(tmp, store=store)
            try:
                self.assertEqual(second.care.snapshot()["bond"], 1)
                self.assertGreaterEqual(second.care.snapshot()["energy"], 90)
            finally:
                second.close()

    def test_badge_only_shows_when_hovering_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.care.state = CareState(hunger=50.0, clean=5.0, mood=50.0, energy=50.0, bond=0.0)
                self.assertEqual(window._hover_badge(), "")

                window._hovered = True
                self.assertEqual(window._hover_badge(), "dirty")
                window._hovered = False
                self.assertEqual(window._hover_badge(), "")
            finally:
                window.close()

    def test_closing_care_panel_in_default_state_restores_original_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.open_care_panel()
                self.assertTrue(window._care_form_active)
                self.assertEqual(window._character_key, "care_idle")

                window._care_panel.hide()

                self.assertFalse(window._care_form_active)
                self.assertEqual(window._character_key, "body")
                self.assertEqual(window._character_assets["body"].name, "qq_lulu_12.gif")
            finally:
                window.close()

    def test_closing_panel_during_bath_keeps_form_until_pet_clicked(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.open_care_panel()
                self.assertTrue(window.start_care_action("bath"))
                window._care_panel.hide()

                # 沐浴动作中关闭面板：不打断动作，也不立即切回原形象
                self.assertTrue(window._care_form_active)
                self.assertEqual(window._care_action, "bath")
                self.assertEqual(window._character_key, "care_idle")

                for _ in range(40):
                    window._advance_care_action()
                self.assertIsNone(window._care_action)
                self.assertTrue(window._care_form_active)
                self.assertEqual(window._character_key, "care_idle")

                # 点击一次噜噜后才恢复原来的形象
                window.mouseReleaseEvent(FakeMouseEvent(Qt.LeftButton))
                self.assertFalse(window._care_form_active)
                self.assertEqual(window._character_key, "body")
                self.assertEqual(window._character_assets["body"].name, "qq_lulu_12.gif")
            finally:
                window.close()

    def test_closing_panel_during_sleep_wakes_and_restores_on_click(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, _ = make_window(tmp)
            try:
                window.open_care_panel()
                self.assertTrue(window.start_care_action("sleep"))
                window._care_panel.hide()
                self.assertTrue(window._care_sleeping)
                self.assertTrue(window._care_form_active)

                window.mouseReleaseEvent(FakeMouseEvent(Qt.LeftButton))

                self.assertFalse(window._care_sleeping)
                self.assertIsNone(window._care_action)
                self.assertFalse(window._care_form_active)
                self.assertEqual(window._character_key, "body")
                self.assertEqual(window._character_assets["body"].name, "qq_lulu_12.gif")
                self.assertEqual(window.care.snapshot()["bond"], 1)
            finally:
                window.close()


class CarePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_food_selection_and_action_signals(self):
        panel = CarePanel()
        events = []
        panel.actionRequested.connect(lambda action, food: events.append((action, food)))
        try:
            panel.set_selected_food("cake")
            self.assertEqual(panel.selected_food(), "cake")
            panel.feed_button.click()
            panel._action_buttons["bath"].click()
            panel._action_buttons["check_status"].click()
            self.assertEqual(events, [("feed", "cake"), ("bath", ""), ("check_status", "")])
        finally:
            panel.close()

    def test_refresh_updates_values_level_and_cooldown(self):
        panel = CarePanel()
        engine = CareEngine(CareState(hunger=50.0, clean=100.0, mood=60.0, energy=70.0, bond=50.0, last_updated=1000.0))
        try:
            engine.act("bath", now=1000.0)
            panel.refresh(engine, now=1010.0)

            self.assertEqual(panel._stat_bars["hunger"].value(), 50)
            self.assertEqual(panel._stat_values["bond"].text(), "53")
            self.assertEqual(panel.level_label.text(), "Lv.3 亲近")
            self.assertFalse(panel._action_buttons["bath"].isEnabled())
            self.assertTrue(panel._action_buttons["wipe"].isEnabled())
            self.assertTrue(panel.feed_button.isEnabled())

            panel.refresh(engine, now=1000.0 + 121.0)
            self.assertTrue(panel._action_buttons["bath"].isEnabled())
        finally:
            panel.close()

    def test_food_and_action_layout_is_aligned(self):
        panel = CarePanel()
        try:
            panel.show()
            self.app.processEvents()
            self.assertEqual(len({b.width() for b in panel._action_buttons.values()}), 1)
            self.assertEqual(len({b.width() for b in panel._food_buttons.values()}), 1)
            self.assertEqual(len({b.height() for b in panel._food_buttons.values()}), 1)
            for food in FOODS:
                text = panel._food_buttons[food.id].text()
                self.assertTrue(text.startswith(f"{food.name}\n"))
                self.assertEqual(len(text.split("\n")), 3, text)
        finally:
            panel.close()

    def test_panel_is_draggable_and_emits_closed_on_hide(self):
        panel = CarePanel()
        hits = []
        panel.closed.connect(lambda: hits.append(True))
        try:
            panel.show()
            panel.move(100, 100)
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(5, 5),
                QPointF(150, 110),
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            panel.mousePressEvent(press)
            move = QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(55, 55),
                QPointF(200, 160),
                Qt.NoButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            panel.mouseMoveEvent(move)
            self.assertEqual(panel.pos(), QPoint(150, 150))

            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(55, 55),
                QPointF(200, 160),
                Qt.LeftButton,
                Qt.NoButton,
                Qt.NoModifier,
            )
            panel.mouseReleaseEvent(release)
            self.assertIsNone(panel._drag_offset)

            panel.hide()
            self.assertEqual(hits, [True])
        finally:
            panel.close()


if __name__ == "__main__":
    unittest.main()
