import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from lulu_pet.assets import AssetManager
from lulu_pet.controller import PetController
from lulu_pet.models import (
    CHARACTER_SCALE_MAX_PERCENT,
    CHARACTER_SCALE_MIN_PERCENT,
    DEFAULT_CHARACTER_SCALE_PERCENT,
    scaled_window_size,
)
from lulu_pet.motion import DesktopBounds, MotionEngine, MotionMode
from lulu_pet.pet_window import PetWindow
import lulu_pet.pet_window as pet_window_module
from lulu_pet.settings import SettingsStore
from lulu_pet.settings_dialog import CharacterSizeDialog, SettingsDialog
from tests.test_menus import action_texts, default_settings, submenu_by_text


class CharacterSizeMathTests(unittest.TestCase):
    def test_default_scale_keeps_window_size(self):
        self.assertEqual(scaled_window_size((184, 151), 100), (184, 151))

    def test_scale_percent_scales_both_dimensions(self):
        self.assertEqual(scaled_window_size((184, 151), 150), (276, 226))
        self.assertEqual(scaled_window_size((184, 151), 50), (92, 76))

    def test_scale_percent_is_clamped(self):
        self.assertEqual(scaled_window_size((184, 151), 10), scaled_window_size((184, 151), 50))
        self.assertEqual(scaled_window_size((184, 151), 999), scaled_window_size((184, 151), 500))


class CharacterSizeSettingsTests(unittest.TestCase):
    def test_missing_scale_defaults_to_100(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = SettingsStore(Path(tmp) / "settings.json").load()
            self.assertEqual(settings.character_scale_percent, DEFAULT_CHARACTER_SCALE_PERCENT)

    def test_scale_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            settings = replace(store.load(), character_scale_percent=140)

            store.save(settings)

            self.assertEqual(store.load().character_scale_percent, 140)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["character_scale_percent"], 140)

    def test_out_of_range_scale_is_clamped_or_defaulted(self):
        for raw, expected in ((5, CHARACTER_SCALE_MIN_PERCENT), (999, CHARACTER_SCALE_MAX_PERCENT), ("abc", 100)):
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "settings.json"
                path.write_text(json.dumps({"character_scale_percent": raw}), encoding="utf-8")

                self.assertEqual(SettingsStore(path).load().character_scale_percent, expected)


class MotionResizeTests(unittest.TestCase):
    def test_resize_keeps_feet_on_floor_and_clamps(self):
        motion = MotionEngine(DesktopBounds(0, 0, 1280, 720), (184, 151))
        motion.y = motion.floor_y
        motion.x = 1280 - 184

        motion.resize(276, 227)

        self.assertEqual(motion.width, 276)
        self.assertEqual(motion.height, 227)
        self.assertEqual(motion.y + motion.height, 720)
        self.assertEqual(motion.x + motion.width, 1280)

    def test_resize_shrink_keeps_bottom_edge(self):
        motion = MotionEngine(DesktopBounds(0, 0, 1280, 720), (184, 151))
        motion.y = motion.floor_y

        motion.resize(92, 76)

        self.assertEqual(motion.y + motion.height, 720)


class CharacterSizeWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, store, **overrides):
        settings = replace(default_settings(), **overrides)
        controller = PetController(AssetManager(None), settings.speech_interval_seconds, settings.contract_name)
        return PetWindow(controller, settings, store)

    def test_saved_scale_is_applied_on_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"character_scale_percent": 150}), encoding="utf-8")
            store = SettingsStore(path)
            settings = store.load()
            controller = PetController(AssetManager(None), settings.speech_interval_seconds, settings.contract_name)

            window = PetWindow(controller, settings, store)
            try:
                self.assertEqual((window.width(), window.height()), scaled_window_size((184, 151), 150))
                self.assertEqual((window.motion.width, window.motion.height), scaled_window_size((184, 151), 150))
            finally:
                window.close()

    def test_setting_scale_resizes_window_keeps_floor_and_saves(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window(store)
            try:
                window.motion.x = window.motion.bounds.right - window.width()
                window.motion.y = window.motion.floor_y
                bottom = window.motion.y + window.height()

                window.set_character_scale_percent(150)

                self.assertEqual((window.width(), window.height()), (330, 270))
                self.assertEqual((window.motion.width, window.motion.height), (330, 270))
                self.assertEqual(window.motion.y + window.height(), bottom)
                self.assertEqual(window.settings.character_scale_percent, 150)
                self.assertEqual(SettingsStore(path).load().character_scale_percent, 150)
            finally:
                window.close()

    def test_scale_is_clamped_and_can_be_restored_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window(store)
            try:
                window.set_character_scale_percent(999)
                self.assertEqual(window.settings.character_scale_percent, CHARACTER_SCALE_MAX_PERCENT)
                window.set_character_scale_percent(10)
                self.assertEqual(window.settings.character_scale_percent, CHARACTER_SCALE_MIN_PERCENT)
            finally:
                window.close()

            restarted_store = SettingsStore(path)
            restarted_settings = restarted_store.load()
            controller = PetController(
                AssetManager(None),
                restarted_settings.speech_interval_seconds,
                restarted_settings.contract_name,
            )
            restarted = PetWindow(controller, restarted_settings, restarted_store)
            try:
                self.assertEqual(restarted.settings.character_scale_percent, CHARACTER_SCALE_MIN_PERCENT)
                self.assertEqual(
                    (restarted.width(), restarted.height()),
                    scaled_window_size(restarted_settings.window_size, 50),
                )
            finally:
                restarted.close()

    def test_scale_menu_lists_presets_and_applies_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window(store)
            try:
                menu = window.context_menu()
                size_menu = submenu_by_text(menu, "形象大小")

                self.assertEqual(
                    action_texts(size_menu),
                    ["迷你（60%）", "小（80%）", "标准（100%）", "大（125%）", "特大（150%）", "自定义大小…"],
                )
                checked = [a.text() for a in size_menu.actions() if a.isChecked()]
                self.assertEqual(checked, ["标准（100%）"])

                next(a for a in size_menu.actions() if a.text() == "大（125%）").trigger()

                self.assertEqual(window.settings.character_scale_percent, 125)
                self.assertEqual(window.width(), 275)
                self.assertEqual(SettingsStore(path).load().character_scale_percent, 125)
            finally:
                window.close()

    def test_size_dialog_previews_live_and_restores_on_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window(store)
            original_size = (window.width(), window.height())
            original_scale = window.settings.character_scale_percent

            class FakeDialog:
                def __init__(self, percent, parent=None):
                    self._value = percent
                    self._callbacks = []
                    self.percentChanged = self

                def connect(self, callback):
                    self._callbacks.append(callback)

                def emit(self, value):
                    for callback in self._callbacks:
                        callback(value)

                def exec(self):
                    self._value = 160
                    self.percentChanged.emit(self._value)
                    return QDialog.DialogCode.Rejected

                def percent(self):
                    return self._value

            original_dialog = pet_window_module.CharacterSizeDialog
            pet_window_module.CharacterSizeDialog = FakeDialog
            try:
                window.open_character_size_dialog()
            finally:
                pet_window_module.CharacterSizeDialog = original_dialog
                try:
                    self.assertEqual((window.width(), window.height()), original_size)
                    self.assertEqual(window.settings.character_scale_percent, original_scale)
                    self.assertEqual(SettingsStore(path).load().character_scale_percent, original_scale)
                finally:
                    window.close()

    def test_size_dialog_accepts_and_saves(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window(store)

            class FakeDialog:
                def __init__(self, percent, parent=None):
                    self._value = percent
                    self._callbacks = []
                    self.percentChanged = self

                def connect(self, callback):
                    self._callbacks.append(callback)

                def emit(self, value):
                    for callback in self._callbacks:
                        callback(value)

                def exec(self):
                    self._value = 140
                    self.percentChanged.emit(self._value)
                    return QDialog.DialogCode.Accepted

                def percent(self):
                    return self._value

            original_dialog = pet_window_module.CharacterSizeDialog
            pet_window_module.CharacterSizeDialog = FakeDialog
            try:
                window.open_character_size_dialog()
                self.assertEqual(window.settings.character_scale_percent, 140)
                self.assertEqual(window.width(), 308)
                self.assertEqual(SettingsStore(path).load().character_scale_percent, 140)
            finally:
                pet_window_module.CharacterSizeDialog = original_dialog
                window.close()


class CharacterSizeDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_slider_range_and_signal(self):
        dialog = CharacterSizeDialog(100)
        seen = []
        dialog.percentChanged.connect(seen.append)

        self.assertEqual(dialog.slider.minimum(), CHARACTER_SCALE_MIN_PERCENT)
        self.assertEqual(dialog.slider.maximum(), CHARACTER_SCALE_MAX_PERCENT)
        self.assertEqual(dialog.percent(), 100)

        dialog.slider.setValue(135)

        self.assertEqual(dialog.percent(), 135)
        self.assertEqual(dialog.value_label.text(), "135%")
        self.assertEqual(seen[-1], 135)

    def test_out_of_range_initial_value_is_clamped(self):
        self.assertEqual(CharacterSizeDialog(900).percent(), CHARACTER_SCALE_MAX_PERCENT)
        self.assertEqual(CharacterSizeDialog(1).percent(), CHARACTER_SCALE_MIN_PERCENT)

    def test_dialog_uses_lulu_warm_brown_theme(self):
        dialog = CharacterSizeDialog(100)
        style = dialog.styleSheet()

        for token in ("#FFF4DA", "#3B271C", "#6F4A33", "#7B4D32", "#C78652", "#E8D2AE", "#FFEBC7"):
            self.assertIn(token, style)
        self.assertEqual(dialog.objectName(), "characterSizeDialog")
        self.assertTrue(dialog.testAttribute(Qt.WA_TranslucentBackground) is False)

        buttons = {button.objectName(): button.text() for button in dialog.findChildren(QPushButton)}
        self.assertEqual(buttons.get("primaryButton"), "\u786e\u5b9a")
        self.assertEqual(buttons.get("secondaryButton"), "\u53d6\u6d88")
        self.assertEqual(buttons.get("closeButton"), "\u00d7")
        hints = [label.text() for label in dialog.findChildren(QLabel) if label.objectName() == "hintLabel"]
        self.assertEqual(hints, ["拖动滑块调节噜噜的大小（50%–500%）"])

    def test_size_dialog_starts_centered_on_screen_and_can_be_dragged(self):
        dialog = CharacterSizeDialog(100)
        screen = QApplication.primaryScreen().availableGeometry()
        center = dialog.frameGeometry().center()
        self.assertLessEqual(abs(center.x() - screen.center().x()), 12)
        self.assertLessEqual(abs(center.y() - screen.center().y()), 12)

        dialog.show()
        self.app.processEvents()
        start = dialog.pos()
        local = QPoint(24, 16)
        global_start = QPointF(dialog.mapToGlobal(local))
        QApplication.sendEvent(
            dialog,
            QMouseEvent(
                QEvent.MouseButtonPress,
                QPointF(local),
                global_start,
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            ),
        )
        global_end = QPointF(global_start.x() + 40, global_start.y() - 25)
        QApplication.sendEvent(
            dialog,
            QMouseEvent(
                QEvent.MouseMove,
                QPointF(local.x() + 40, local.y() - 25),
                global_end,
                Qt.NoButton,
                Qt.LeftButton,
                Qt.NoModifier,
            ),
        )
        QApplication.sendEvent(
            dialog,
            QMouseEvent(
                QEvent.MouseButtonRelease,
                QPointF(local.x() + 40, local.y() - 25),
                global_end,
                Qt.LeftButton,
                Qt.NoButton,
                Qt.NoModifier,
            ),
        )
        self.app.processEvents()
        self.assertEqual(dialog.pos() - start, QPoint(40, -25))
        dialog.close()

    def test_settings_dialog_keeps_character_and_scale_fields(self):
        settings = replace(default_settings(), character_file="640 (1).gif", character_scale_percent=140)
        dialog = SettingsDialog(settings)

        result = dialog.to_settings(settings)

        self.assertEqual(result.character_file, "640 (1).gif")
        self.assertEqual(result.character_scale_percent, 140)


if __name__ == "__main__":
    unittest.main()
