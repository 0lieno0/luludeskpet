import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from lulu_pet.assets import AssetManager
from lulu_pet.controller import PetController
from lulu_pet.paths import resource_path
from lulu_pet.pet_window import PetWindow
from lulu_pet.settings import SettingsStore
import lulu_pet.pet_window as pet_window_module
from tests.test_menus import default_settings


GIFS_DIR = resource_path("assets", "lulu_transparent_gifs")


class PersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_window(self, store: SettingsStore) -> PetWindow:
        settings = store.load()
        controller = PetController(
            AssetManager(None),
            settings.speech_interval_seconds,
            settings.contract_name,
        )
        return PetWindow(controller, settings, store)

    def _window_with_defaults(self, store, **overrides) -> PetWindow:
        settings = replace(default_settings(), **overrides)
        controller = PetController(AssetManager(None), settings.speech_interval_seconds, settings.contract_name)
        return PetWindow(controller, settings, store)

    def test_saved_character_and_contract_name_are_restored_on_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps({"contract_name": "露露", "character_file": "640 (1).gif"}),
                encoding="utf-8",
            )
            window = self._make_window(SettingsStore(path))
            try:
                self.assertEqual(window._character_assets["body"].name, "640 (1).gif")
                self.assertEqual(window.controller.contract_name, "露露")
                self.assertEqual(window.settings.contract_name, "露露")
                self.assertFalse(window._pixmap.isNull())
            finally:
                window.close()

    def test_gallery_choice_is_saved_immediately_and_restored_next_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window_with_defaults(store)
            try:
                window._apply_gallery_character(str(GIFS_DIR / "640 (1).gif"))

                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["character_file"], "640 (1).gif")
                self.assertEqual(window.settings.character_file, "640 (1).gif")
            finally:
                window.close()

            restarted = self._make_window(SettingsStore(path))
            try:
                self.assertEqual(restarted._character_assets["body"].name, "640 (1).gif")
            finally:
                restarted.close()

    def test_menu_character_choice_updates_saved_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window_with_defaults(store)
            try:
                window.show_proud_character()
                self.assertEqual(SettingsStore(path).load().character_file, "lulu_transparent_09.gif")

                window.show_extra_character("小鸭噜噜")
                self.assertEqual(
                    SettingsStore(path).load().character_file,
                    "640 - 2026-05-14T123937.674.gif",
                )
            finally:
                window.close()

    def test_close_event_saves_current_character_and_contract_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window_with_defaults(store)
            # 模拟退出前内存里的最终状态：更换了形象、改了契约称呼但还没单独落盘
            window._character_assets["body"] = GIFS_DIR / "640 (94).gif"
            window.settings = replace(window.settings, contract_name="大佬", character_file="qq_lulu_12.gif")

            window.close()

            saved = SettingsStore(path).load()
            self.assertEqual(saved.character_file, "640 (94).gif")
            self.assertEqual(saved.contract_name, "大佬")

    def test_sign_contract_saves_both_contract_name_and_current_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window_with_defaults(store, character_file="640 (1).gif")
            original = pet_window_module.ContractDialog.get_contract_name
            pet_window_module.ContractDialog.get_contract_name = staticmethod(
                lambda *args, **kwargs: ("阿噜", True)
            )
            try:
                window.sign_contract()
                saved = SettingsStore(path).load()
                self.assertEqual(saved.contract_name, "阿噜")
                self.assertEqual(saved.character_file, "640 (1).gif")
            finally:
                pet_window_module.ContractDialog.get_contract_name = original
                window.close()

    def test_quit_signal_persists_state_before_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            window = self._window_with_defaults(store)
            window._character_assets["body"] = GIFS_DIR / "640 (1).gif"
            window.settings = replace(window.settings, contract_name="小噜")
            self.app.aboutToQuit.connect(window.save_state)
            try:
                QTimer.singleShot(0, self.app.quit)
                self.app.exec()
            finally:
                self.app.aboutToQuit.disconnect(window.save_state)
                window.close()

            saved = SettingsStore(path).load()
            self.assertEqual(saved.character_file, "640 (1).gif")
            self.assertEqual(saved.contract_name, "小噜")

    def test_missing_saved_character_falls_back_to_default_and_repairs_on_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"character_file": "gone.gif"}), encoding="utf-8")
            window = self._make_window(SettingsStore(path))
            try:
                self.assertEqual(window._character_assets["body"].name, "qq_lulu_12.gif")
            finally:
                window.close()

            self.assertEqual(SettingsStore(path).load().character_file, "qq_lulu_12.gif")


if __name__ == "__main__":
    unittest.main()
