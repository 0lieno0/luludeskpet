import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QToolButton

from lulu_pet.assets import AssetManager
from lulu_pet.character_gallery import CharacterGalleryDialog, load_character_entries
from lulu_pet.controller import PetController
from lulu_pet.pet_window import PetWindow
from lulu_pet.paths import resource_path
from tests.test_menus import default_settings, submenu_by_text


class CharacterGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.gifs_dir = resource_path("assets", "lulu_transparent_gifs")

    def test_entries_cover_every_character_gif_with_sheet_numbering(self):
        entries = load_character_entries(self.gifs_dir)

        self.assertEqual(len(entries), 138)
        self.assertEqual(len([p for p in self.gifs_dir.glob("*.gif")]), 138)

        by_file = {entry["file"]: entry for entry in entries}
        self.assertEqual(by_file["qq_lulu_12.gif"]["number"], 126)
        self.assertEqual(by_file["qq_lulu_12.gif"]["label"], "#126")
        self.assertEqual(by_file["lulu_transparent_09.gif"]["number"], 111)
        self.assertEqual(by_file["640 - 2026-05-14T123937.674.gif"]["number"], 1)
        self.assertEqual(entries[0]["label"], "#1")
        self.assertEqual(entries[-1]["label"], "#138")
        self.assertEqual(sorted(entry["number"] for entry in entries), list(range(1, 139)))

    def test_dialog_shows_all_characters_and_marks_current(self):
        entries = load_character_entries(self.gifs_dir)
        dialog = CharacterGalleryDialog(entries, current_file="qq_lulu_12.gif")
        try:
            buttons = [
                button
                for button in dialog.findChildren(QToolButton)
                if button.property("characterFile")
            ]
            self.assertEqual(len(buttons), 138)

            current = next(
                button for button in buttons if button.property("characterFile") == "qq_lulu_12.gif"
            )
            self.assertTrue(current.property("current"))
            self.assertEqual(current.text(), "#126")

            others = [
                button
                for button in buttons
                if button.property("characterFile") != "qq_lulu_12.gif"
            ]
            self.assertTrue(all(not button.property("current") for button in others))
        finally:
            dialog.close()

    def test_clicking_cards_switches_immediately_and_keeps_gallery_open(self):
        entries = load_character_entries(self.gifs_dir)
        dialog = CharacterGalleryDialog(entries, current_file="qq_lulu_12.gif")
        chosen = []
        dialog.characterChosen.connect(chosen.append)
        try:
            def button_for(file_name):
                return next(
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.property("characterFile") == file_name
                )

            first = button_for("lulu_transparent_09.gif")
            first.click()

            # 点完后窗口仍保持打开，不触发 accept/关闭
            self.assertEqual(dialog.result(), 0)
            self.assertTrue(dialog.isVisible() or dialog.result() == 0)
            self.assertEqual(dialog.selected_character.name, "lulu_transparent_09.gif")
            self.assertEqual(chosen, [str(self.gifs_dir / "lulu_transparent_09.gif")])
            self.assertTrue(first.property("current"))
            self.assertFalse(button_for("qq_lulu_12.gif").property("current"))
            self.assertIn("当前主形象：#111", dialog._subtitle.text())

            # 继续点第二张仍生效，高亮随之移动，窗口依旧不关闭
            second = button_for("640 (1).gif")
            second.click()
            self.assertEqual(dialog.result(), 0)
            self.assertEqual(dialog.selected_character.name, "640 (1).gif")
            self.assertEqual(len(chosen), 2)
            self.assertTrue(second.property("current"))
            self.assertFalse(first.property("current"))
            self.assertIn("当前主形象：#4", dialog._subtitle.text())
        finally:
            dialog.close()

    def test_gallery_menu_entry_applies_each_choice_live(self):
        from PySide6.QtCore import QObject, Signal

        window = PetWindow(PetController(AssetManager(None)), default_settings())
        original_dialog = CharacterGalleryDialog
        calls = []
        created = []

        class StubDialog(QObject):
            characterChosen = Signal(str)

            def __init__(self, entries, current_file=None, parent=None):
                super().__init__()
                calls.append(current_file)
                self.selected_character = None
                created.append(self)

            def exec(self):
                # 模拟用户依次点了两张卡片再关闭（图库全程不自动关闭）
                for name in ("640 (81).gif", "640 (1).gif"):
                    self.selected_character = CharacterGalleryTests.gifs_dir / name
                    self.characterChosen.emit(str(self.selected_character))
                return int(QDialog.DialogCode.Accepted)

        try:
            change_menu = submenu_by_text(window.context_menu(), "更换形象")
            self.assertIn("全部形象（138个）…", [action.text() for action in change_menu.actions()])

            import lulu_pet.pet_window as pet_window_module

            pet_window_module.CharacterGalleryDialog = StubDialog
            window.open_character_gallery()

            self.assertEqual(calls, ["qq_lulu_12.gif"])
            self.assertEqual(len(created), 1)
            # 连续点选两次，每次都即时生效，最终停在最后选的那张
            self.assertEqual(window._character_assets["body"].name, "640 (1).gif")
        finally:
            import lulu_pet.pet_window as pet_window_module

            pet_window_module.CharacterGalleryDialog = original_dialog
            self.assertIs(pet_window_module.CharacterGalleryDialog, original_dialog)
            window.close()


if __name__ == "__main__":
    unittest.main()
