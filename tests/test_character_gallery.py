import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QToolButton

from lulu_pet.assets import AssetManager
from lulu_pet.character_gallery import (
    CARD_WIDTH,
    CARD_HEIGHT,
    CharacterGalleryDialog,
    build_delete_confirm,
    load_character_entries,
    load_custom_character_entries,
    load_favorites,
    migrate_legacy_gallery_data,
)
from lulu_pet.controller import PetController
from lulu_pet.pet_window import PetWindow
from lulu_pet.paths import resource_path, user_characters_dir, user_favorites_path
from tests.test_menus import default_settings, submenu_by_text


def write_test_image(path: Path, color: str = "#FF8800", size: int = 32) -> Path:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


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

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            # 隔离真实用户的自定义形象目录，避免测试结果随用户数据变化。
            empty_custom = Path(tmp) / "characters"
            with mock.patch("lulu_pet.pet_window.user_characters_dir", return_value=empty_custom):
                window = PetWindow(PetController(AssetManager(None)), default_settings())
                original_dialog = CharacterGalleryDialog
                calls = []
                created = []

                class StubDialog(QObject):
                    characterChosen = Signal(str)

                    def __init__(
                        self,
                        entries,
                        current_file=None,
                        parent=None,
                        *,
                        custom_dir=None,
                        fallback_character=None,
                        rotate_enabled=False,
                        rotate_seconds=10,
                    ):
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

class CustomCharacterGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.gifs_dir = resource_path("assets", "lulu_transparent_gifs")

    def make_dialog(self, custom_dir, favorites_path, entries=None, current_file="qq_lulu_12.gif"):
        if entries is None:
            entries = load_character_entries(self.gifs_dir, custom_dir)
        return CharacterGalleryDialog(
            entries,
            current_file=current_file,
            custom_dir=custom_dir,
            favorites_path=favorites_path,
        )

    def favorite_button_for(self, dialog, file_name):
        return next(
            button
            for button in dialog.findChildren(QToolButton)
            if button.objectName() == "favoriteButton" and button.property("favoriteFor") == file_name
        )

    def test_custom_entries_appended_bottom_and_add_card_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            custom.mkdir()
            favorites = Path(tmp) / "favorites.json"
            write_test_image(custom / "first.png", "#FF8800")
            write_test_image(custom / "second.png", "#00AAFF")
            entries = load_character_entries(self.gifs_dir, custom)

            self.assertEqual(len(entries), 140)
            self.assertEqual([entry["label"] for entry in entries[-2:]], ["自定义1", "自定义2"])
            self.assertTrue(all(entry.get("custom") for entry in entries[-2:]))
            self.assertFalse(any(entry.get("custom") for entry in entries[:-2]))
            self.assertEqual(
                [entry["file"] for entry in load_custom_character_entries(custom)],
                ["first.png", "second.png"],
            )

            dialog = self.make_dialog(custom, favorites, entries)
            try:
                self.assertEqual(dialog._buttons[-1].property("characterFile"), "second.png")
                add_buttons = [
                    button for button in dialog.findChildren(QToolButton) if button.property("galleryAdd")
                ]
                self.assertEqual(len(add_buttons), 1)
                self.assertEqual(add_buttons[0].text(), "添加自定义")
                self.assertEqual(dialog._grid.count(), 141)
                self.assertIs(dialog._grid.itemAt(dialog._grid.count() - 1).widget(), add_buttons[0])
                self.assertIn("共 140 个", dialog._title.text())
            finally:
                dialog.close()

    def test_add_custom_character_copies_refreshes_and_applies(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            source = write_test_image(Path(tmp) / "my_lulu.png")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                target = dialog.add_custom_character(source)
                self.assertEqual(target, custom / "my_lulu.png")
                self.assertTrue(target.is_file())
                self.assertEqual(target.read_bytes(), source.read_bytes())
                self.assertEqual(len(dialog._entries), 139)
                self.assertEqual(dialog._entries[-1]["label"], "自定义1")
                self.assertTrue(dialog._entries[-1]["custom"])
                self.assertEqual(dialog.selected_character, target)
                self.assertEqual(chosen, [str(target)])
                self.assertIn("共 139 个", dialog._title.text())
                current = next(
                    button for button in dialog._buttons if button.property("characterFile") == "my_lulu.png"
                )
                self.assertTrue(current.property("current"))
                self.assertTrue(current.property("custom"))
                self.assertIn("当前主形象：自定义1", dialog._subtitle.text())

                # 重复添加同名文件不覆盖，自动加序号
                second = dialog.add_custom_character(source)
                self.assertEqual(second, custom / "my_lulu_2.png")
                self.assertEqual(len(dialog._entries), 140)

                # 与内置同名时自动改名，避免和内置形象混淆
                third = dialog.add_custom_character(self.gifs_dir / "qq_lulu_12.gif")
                self.assertEqual(third.name, "qq_lulu_12_2.gif")
                self.assertEqual(len(dialog._entries), 141)

                add_buttons = [
                    button for button in dialog.findChildren(QToolButton) if button.property("galleryAdd")
                ]
                self.assertEqual(len(add_buttons), 1)
                self.assertIs(dialog._grid.itemAt(dialog._grid.count() - 1).widget(), add_buttons[0])
            finally:
                dialog.close()

    def test_add_custom_character_rejects_invalid_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                bad_ext = Path(tmp) / "note.txt"
                bad_ext.write_text("hi", encoding="utf-8")
                broken = Path(tmp) / "broken.png"
                broken.write_bytes(b"not an image")
                with mock.patch("lulu_pet.character_gallery.QMessageBox.warning") as warn:
                    self.assertIsNone(dialog.add_custom_character(bad_ext))
                    self.assertIsNone(dialog.add_custom_character(broken))
                    self.assertEqual(warn.call_count, 2)
                self.assertEqual(len(dialog._entries), 138)
                self.assertFalse(custom.exists())
            finally:
                dialog.close()


    def test_add_multiple_custom_characters_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            sources = [
                write_test_image(Path(tmp) / "wx_01.png", "#FF8800"),
                write_test_image(Path(tmp) / "wx_02.png", "#00AAFF"),
                write_test_image(Path(tmp) / "wx_03.png", "#44CC88"),
            ]
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                targets = dialog.add_custom_characters(sources)
                self.assertEqual([target.name for target in targets], ["wx_01.png", "wx_02.png", "wx_03.png"])
                for target in targets:
                    self.assertTrue(target.is_file())
                self.assertEqual(len(dialog._entries), 141)
                self.assertEqual(
                    [entry["label"] for entry in dialog._entries[-3:]],
                    ["自定义1", "自定义2", "自定义3"],
                )
                # 批量导入只应用第一张，图库只刷新一次
                self.assertEqual(dialog.selected_character, targets[0])
                self.assertEqual(chosen, [str(targets[0])])
                self.assertIn("共 141 个", dialog._title.text())
                self.assertEqual(dialog._buttons[-1].property("characterFile"), "wx_03.png")
                add_buttons = [
                    button for button in dialog.findChildren(QToolButton) if button.property("galleryAdd")
                ]
                self.assertIs(dialog._grid.itemAt(dialog._grid.count() - 1).widget(), add_buttons[0])
            finally:
                dialog.close()

    def test_add_custom_characters_skips_invalid_and_summarizes_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            good_a = write_test_image(Path(tmp) / "ok_1.png", "#FF8800")
            good_b = write_test_image(Path(tmp) / "ok_2.png", "#00AAFF")
            bad_ext = Path(tmp) / "note.txt"
            bad_ext.write_text("hi", encoding="utf-8")
            broken = Path(tmp) / "broken.png"
            broken.write_bytes(b"not an image")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                with mock.patch("lulu_pet.character_gallery.QMessageBox.warning") as warn:
                    added = dialog.add_custom_characters([good_a, bad_ext, broken, good_b])
                self.assertEqual([path.name for path in added], ["ok_1.png", "ok_2.png"])
                self.assertEqual(warn.call_count, 1)
                message = warn.call_args[0][2]
                self.assertIn("2 个文件没能添加", message)
                self.assertEqual(len(dialog._entries), 140)
                self.assertEqual([entry["file"] for entry in dialog._entries[-2:]], ["ok_1.png", "ok_2.png"])
            finally:
                dialog.close()

    def test_add_button_dialog_allows_multi_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            first = write_test_image(Path(tmp) / "a.png", "#FF8800")
            second = write_test_image(Path(tmp) / "b.png", "#00AAFF")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                with mock.patch(
                    "lulu_pet.character_gallery.QFileDialog.getOpenFileNames",
                    return_value=([str(first), str(second)], "图片 (*.gif *.png)"),
                ) as picker:
                    dialog._on_add_clicked()
                self.assertEqual(picker.call_count, 1)
                self.assertEqual(len(dialog._entries), 140)
                self.assertEqual([entry["file"] for entry in dialog._entries[-2:]], ["a.png", "b.png"])
                self.assertEqual(dialog.selected_character, custom / "a.png")
            finally:
                dialog.close()

    def test_favorite_pins_to_top_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                card = next(
                    button
                    for button in dialog._buttons
                    if button.property("characterFile") == "lulu_transparent_09.gif"
                )
                star = self.favorite_button_for(dialog, "lulu_transparent_09.gif")
                self.assertFalse(star.property("favorite"))
                self.assertEqual(star.toolTip(), "喜欢并置顶")
                self.assertTrue(star.isHidden())
                self.assertGreaterEqual(star.x(), CARD_WIDTH // 2)
                self.assertLessEqual(star.y(), CARD_HEIGHT // 4)
                self.assertLessEqual(star.x() + star.width(), CARD_WIDTH)
                self.assertIs(star.parentWidget(), card)
                self.assertIsNone(card.findChild(QLabel, "pinBadge"))

                star.click()
                self.assertEqual(dialog._buttons[0].property("characterFile"), "lulu_transparent_09.gif")
                self.assertTrue(dialog._buttons[0].property("favorite"))
                self.assertTrue(dialog._buttons[0].property("pinned"))
                star = self.favorite_button_for(dialog, "lulu_transparent_09.gif")
                self.assertTrue(star.property("favorite"))
                self.assertFalse(star.isHidden())
                self.assertEqual(star.toolTip(), "取消喜欢")
                badge = dialog._buttons[0].findChild(QLabel, "pinBadge")
                self.assertIsNotNone(badge)
                self.assertEqual(badge.text(), "置顶")
                self.assertEqual(chosen, [])
                self.assertIsNone(dialog.selected_character)
                self.assertEqual(
                    json.loads(favorites.read_text(encoding="utf-8"))["favorites"],
                    ["lulu_transparent_09.gif"],
                )

                # 再喜欢另一张：最近喜欢的排最前
                self.favorite_button_for(dialog, "640 (1).gif").click()
                self.assertEqual(
                    [button.property("characterFile") for button in dialog._buttons[:2]],
                    ["640 (1).gif", "lulu_transparent_09.gif"],
                )

                # 重新打开图库后依然置顶
                reopened = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
                try:
                    self.assertEqual(
                        [button.property("characterFile") for button in reopened._buttons[:2]],
                        ["640 (1).gif", "lulu_transparent_09.gif"],
                    )
                    self.assertTrue(self.favorite_button_for(reopened, "640 (1).gif").property("favorite"))
                    self.assertFalse(self.favorite_button_for(reopened, "640 (1).gif").isHidden())

                    # 取消喜欢后回到原位置，其余收藏保持置顶
                    self.favorite_button_for(reopened, "640 (1).gif").click()
                    self.assertEqual(reopened._buttons[0].property("characterFile"), "lulu_transparent_09.gif")
                    self.assertFalse(
                        next(
                            button
                            for button in reopened._buttons
                            if button.property("characterFile") == "640 (1).gif"
                        ).property("favorite")
                    )
                    self.assertEqual(
                        json.loads(favorites.read_text(encoding="utf-8"))["favorites"],
                        ["lulu_transparent_09.gif"],
                    )
                    self.assertIsNone(reopened.selected_character)
                finally:
                    reopened.close()
            finally:
                dialog.close()

    def test_pet_window_resolves_custom_character_and_menu_count(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom = Path(tmp) / "characters"
            custom.mkdir()
            write_test_image(custom / "my_lulu.png")
            with mock.patch("lulu_pet.pet_window.user_characters_dir", return_value=custom):
                window = PetWindow(PetController(AssetManager(None)), default_settings())
                try:
                    self.assertEqual(window._resolve_character_asset("my_lulu.png"), custom / "my_lulu.png")
                    self.assertEqual(window._resolve_character_asset("missing.png").name, "qq_lulu_12.gif")
                    window._set_body_character(custom / "my_lulu.png")
                    self.assertEqual(window.settings.character_file, "my_lulu.png")
                    self.assertEqual(window._character_assets["body"], custom / "my_lulu.png")
                    change_menu = submenu_by_text(window.context_menu(), "更换形象")
                    self.assertIn("全部形象（139个）…", [action.text() for action in change_menu.actions()])
                finally:
                    window.close()

    def test_gallery_paths_live_in_pet_config_not_appdata(self):
        self.assertEqual(user_characters_dir(), resource_path("config") / "characters")
        self.assertEqual(user_favorites_path(), resource_path("config") / "character_favorites.json")
        self.assertNotIn("AppData", str(user_characters_dir()))
        self.assertNotIn("AppData", str(user_favorites_path()))

    def test_legacy_appdata_gallery_data_migrates_into_pet_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_chars = Path(tmp) / "appdata" / "characters"
            old_favs = Path(tmp) / "appdata" / "character_favorites.json"
            new_chars = Path(tmp) / "petdir" / "config" / "characters"
            new_favs = Path(tmp) / "petdir" / "config" / "character_favorites.json"
            write_test_image(old_chars / "old.png", "#FF8800")
            old_favs.write_text(json.dumps({"favorites": ["old.png"]}), encoding="utf-8")
            with mock.patch(
                "lulu_pet.character_gallery.legacy_user_characters_dir", return_value=old_chars
            ), mock.patch(
                "lulu_pet.character_gallery.legacy_user_favorites_path", return_value=old_favs
            ), mock.patch(
                "lulu_pet.character_gallery.user_characters_dir", return_value=new_chars
            ), mock.patch(
                "lulu_pet.character_gallery.user_favorites_path", return_value=new_favs
            ):
                migrate_legacy_gallery_data()
                self.assertTrue((new_chars / "old.png").is_file())
                self.assertEqual((new_chars / "old.png").read_bytes(), (old_chars / "old.png").read_bytes())
                self.assertEqual(load_favorites(new_favs), ["old.png"])
                # 已有新数据时不覆盖
                (new_chars / "old.png").write_bytes(b"newer")
                migrate_legacy_gallery_data()
                self.assertEqual((new_chars / "old.png").read_bytes(), b"newer")

    def test_delete_custom_character_removes_file_renumbers_and_clears_favorite(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            first = write_test_image(custom / "a.png", "#FF8800")
            second = write_test_image(custom / "b.png", "#00AAFF")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                self.favorite_button_for(dialog, "b.png").click()
                self.assertEqual(dialog._buttons[0].property("characterFile"), "b.png")
                self.assertTrue(dialog.delete_custom_character("b.png", confirm=False))
                self.assertFalse(second.exists())
                self.assertTrue(first.exists())
                self.assertEqual([entry["file"] for entry in dialog._entries[-1:]], ["a.png"])
                self.assertEqual(dialog._entries[-1]["label"], "自定义1")
                self.assertNotIn("b.png", dialog._favorites)
                self.assertEqual(load_favorites(favorites), [])
                self.assertEqual(chosen, [])
                delete_buttons = [
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "deleteButton"
                ]
                self.assertEqual(len(delete_buttons), 1)
                self.assertEqual(delete_buttons[0].property("deleteFor"), "a.png")
            finally:
                dialog.close()

    def test_delete_current_custom_character_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            keep = write_test_image(custom / "keep.png", "#00AAFF")
            target = write_test_image(custom / "mine.png", "#FF8800")
            fallback = self.gifs_dir / "qq_lulu_12.gif"
            dialog = CharacterGalleryDialog(
                load_character_entries(self.gifs_dir, custom),
                current_file="mine.png",
                custom_dir=custom,
                favorites_path=favorites,
                fallback_character=fallback,
            )
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                self.assertTrue(dialog.delete_custom_character("mine.png", confirm=False))
                self.assertFalse(target.exists())
                self.assertTrue(keep.exists())
                self.assertEqual(chosen, [str(fallback)])
                self.assertEqual(dialog.selected_character, fallback)
                self.assertEqual(dialog._current_file, "qq_lulu_12.gif")
                current = next(
                    button
                    for button in dialog._buttons
                    if button.property("characterFile") == "qq_lulu_12.gif"
                )
                self.assertTrue(current.property("current"))
            finally:
                dialog.close()

    def test_delete_custom_character_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            target = write_test_image(custom / "mine.png", "#FF8800")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                with mock.patch.object(
                    CharacterGalleryDialog, "_confirm_delete", return_value=False
                ) as ask:
                    self.assertFalse(dialog.delete_custom_character("mine.png"))
                self.assertEqual(ask.call_count, 1)
                self.assertTrue(target.exists())
                with mock.patch.object(CharacterGalleryDialog, "_confirm_delete", return_value=True):
                    self.assertTrue(dialog.delete_custom_character("mine.png"))
                self.assertFalse(target.exists())
            finally:
                dialog.close()

    def test_delete_confirmation_dialog_defaults_to_cancel(self):
        box, delete_button, cancel_button = build_delete_confirm(None, "自定义1")
        try:
            self.assertEqual(delete_button.text(), "删除")
            self.assertEqual(cancel_button.text(), "取消")
            self.assertIs(box.defaultButton(), cancel_button)
            self.assertIs(box.escapeButton(), cancel_button)
            self.assertIn("自定义1", box.text())
            self.assertIn("无法恢复", box.informativeText())
        finally:
            box.close()

    def test_delete_button_click_uses_secondary_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            target = write_test_image(custom / "mine.png", "#FF8800")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                delete = next(
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "deleteButton" and button.property("deleteFor") == "mine.png"
                )
                with mock.patch.object(
                    CharacterGalleryDialog, "_confirm_delete", return_value=False
                ) as confirm:
                    delete.click()
                    self.assertTrue(target.exists())
                self.assertEqual(confirm.call_count, 1)
                delete = next(
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "deleteButton" and button.property("deleteFor") == "mine.png"
                )
                with mock.patch.object(CharacterGalleryDialog, "_confirm_delete", return_value=True):
                    delete.click()
                self.assertFalse(target.exists())
            finally:
                dialog.close()

    def test_custom_card_delete_button_sits_in_same_column_below_favorite(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            write_test_image(custom / "mine.png", "#FF8800")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                heart = self.favorite_button_for(dialog, "mine.png")
                delete = next(
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "deleteButton" and button.property("deleteFor") == "mine.png"
                )
                self.assertEqual(delete.x(), heart.x())
                self.assertEqual(delete.geometry().right(), heart.geometry().right())
                self.assertGreaterEqual(delete.y(), heart.y() + heart.height())
                self.assertLessEqual(delete.geometry().bottom(), CARD_HEIGHT)
                self.assertIn("心形下方", dialog._subtitle.text())
            finally:
                dialog.close()

    def test_delete_failure_keeps_entry_and_restores_current_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            mine = write_test_image(custom / "mine.png", "#FF8800")
            fallback = self.gifs_dir / "qq_lulu_12.gif"
            dialog = CharacterGalleryDialog(
                load_character_entries(self.gifs_dir, custom),
                current_file="mine.png",
                custom_dir=custom,
                favorites_path=favorites,
                fallback_character=fallback,
            )
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                with mock.patch.object(
                    CharacterGalleryDialog,
                    "_remove_character_file",
                    side_effect=PermissionError("另一个程序正在使用此文件"),
                ), mock.patch("lulu_pet.character_gallery.QMessageBox.warning") as warn:
                    self.assertFalse(dialog.delete_custom_character("mine.png", confirm=False))
                self.assertEqual(warn.call_count, 1)
                self.assertTrue(mine.exists())
                self.assertEqual([entry["file"] for entry in dialog._entries if entry.get("custom")], ["mine.png"])
                self.assertEqual(dialog._current_file, "mine.png")
                self.assertEqual(chosen, [str(fallback), str(mine)])
                self.assertEqual(dialog._entries[-1]["label"], "自定义1")
            finally:
                dialog.close()

    def test_playing_custom_gif_does_not_lock_file_for_deletion(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom = Path(tmp) / "characters"
            custom.mkdir()
            mine = custom / "mine.gif"
            shutil.copy2(self.gifs_dir / "640 (1).gif", mine)
            window = PetWindow(PetController(AssetManager(None)), default_settings())
            try:
                window._set_body_character(mine, save=False)
                self.assertIsNotNone(window._movie)
                self.assertTrue(window._movie.isValid())
                QApplication.processEvents()
                # 正在播放时也能删掉文件（内存 QBuffer 播放，不占用文件句柄）。
                mine.unlink()
                self.assertFalse(mine.exists())
            finally:
                window.close()

    def test_delete_current_playing_custom_gif_switches_pet_and_removes_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            mine = custom / "mine.gif"
            custom.mkdir()
            shutil.copy2(self.gifs_dir / "640 (1).gif", mine)
            window = PetWindow(PetController(AssetManager(None)), default_settings())
            try:
                fallback = self.gifs_dir / "qq_lulu_12.gif"
                window._set_body_character(mine, save=False)
                dialog = CharacterGalleryDialog(
                    load_character_entries(self.gifs_dir, custom),
                    current_file="mine.gif",
                    parent=window,
                    custom_dir=custom,
                    favorites_path=favorites,
                    fallback_character=fallback,
                )
                dialog.characterChosen.connect(window._apply_gallery_character)
                try:
                    self.assertTrue(dialog.delete_custom_character("mine.gif", confirm=False))
                    self.assertFalse(mine.exists())
                    self.assertEqual(window._character_assets["body"], fallback)
                    self.assertEqual(window.settings.character_file, "qq_lulu_12.gif")
                    self.assertEqual(dialog._current_file, "qq_lulu_12.gif")
                    self.assertEqual([entry for entry in dialog._entries if entry.get("custom")], [])
                finally:
                    dialog.close()
            finally:
                window.close()


    def test_shelf_lists_favorites_in_order_and_click_switches(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            write_test_image(custom / "mine.png", "#FF8800")
            favorites.write_text(
                json.dumps({"favorites": ["mine.png", "640 (1).gif"]}),
                encoding="utf-8",
            )
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            chosen = []
            dialog.characterChosen.connect(chosen.append)
            try:
                shelf_buttons = [
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "shelfAvatar"
                ]
                self.assertEqual(
                    [button.property("shelfFor") for button in shelf_buttons],
                    ["mine.png", "640 (1).gif"],
                )
                self.assertEqual([button.x() for button in shelf_buttons], sorted(button.x() for button in shelf_buttons))
                self.assertTrue(shelf_buttons[0].isHidden() is False)
                shelf_buttons[1].click()
                self.assertEqual(dialog.selected_character, self.gifs_dir / "640 (1).gif")
                self.assertEqual(chosen, [str(self.gifs_dir / "640 (1).gif")])
                self.assertTrue(shelf_buttons[1].property("shelfCurrent"))
                self.assertFalse(shelf_buttons[0].property("shelfCurrent"))

                # 取消喜欢后收藏条同步移除，清空后显示提示
                self.favorite_button_for(dialog, "mine.png").click()
                self.assertEqual(
                    [
                        button.property("shelfFor")
                        for button in dialog.findChildren(QToolButton)
                        if button.objectName() == "shelfAvatar"
                    ],
                    ["640 (1).gif"],
                )
                self.favorite_button_for(dialog, "640 (1).gif").click()
                self.assertEqual(
                    [
                        button
                        for button in dialog.findChildren(QToolButton)
                        if button.objectName() == "shelfAvatar"
                    ],
                    [],
                )
                empty = dialog._shelf_container.findChild(QLabel, "shelfEmpty")
                self.assertIsNotNone(empty)
                self.assertIn("还没有喜欢的形象", empty.text())
            finally:
                dialog.close()

    def test_hover_reveals_card_buttons_and_pinned_cards_always_show_heart(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            write_test_image(custom / "mine.png", "#FF8800")
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            try:
                normal = "lulu_transparent_09.gif"
                normal_heart = self.favorite_button_for(dialog, normal)
                mine_delete = next(
                    button
                    for button in dialog.findChildren(QToolButton)
                    if button.objectName() == "deleteButton" and button.property("deleteFor") == "mine.png"
                )
                self.assertTrue(normal_heart.isHidden())
                self.assertTrue(mine_delete.isHidden())

                # 鼠标移到普通卡片：心形浮出，删除按钮仍不显示
                dialog._set_hover_card(normal)
                self.assertFalse(normal_heart.isHidden())
                self.assertTrue(mine_delete.isHidden())

                # 鼠标移到自定义卡片：心形 + × 都浮出；离开后全部收起
                dialog._set_hover_card("mine.png")
                self.assertFalse(mine_delete.isHidden())
                self.assertFalse(self.favorite_button_for(dialog, "mine.png").isHidden())
                self.assertTrue(normal_heart.isHidden())
                dialog._set_hover_card(None)
                self.assertTrue(mine_delete.isHidden())
                self.assertTrue(self.favorite_button_for(dialog, "mine.png").isHidden())

                # 通过真实 Enter/Leave 事件触发悬停
                from PySide6.QtCore import QEvent

                card = next(
                    button
                    for button in dialog._buttons
                    if button.property("characterFile") == normal
                )
                QApplication.sendEvent(card, QEvent(QEvent.Type.Enter))
                self.assertEqual(dialog._hovered_file, normal)
                self.assertFalse(self.favorite_button_for(dialog, normal).isHidden())
                QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))
                self.assertIsNone(dialog._hovered_file)
                self.assertTrue(self.favorite_button_for(dialog, normal).isHidden())

                # 喜欢置顶后心形常显、带金边与「置顶」标
                self.favorite_button_for(dialog, normal).click()
                pinned_card = next(
                    button
                    for button in dialog._buttons
                    if button.property("characterFile") == normal
                )
                self.assertTrue(pinned_card.property("pinned"))
                self.assertFalse(self.favorite_button_for(dialog, normal).isHidden())
                self.assertEqual(pinned_card.findChild(QLabel, "pinBadge").text(), "置顶")
            finally:
                dialog.close()

    def test_rotate_controls_emit_settings_and_respect_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            favorites = Path(tmp) / "favorites.json"
            dialog = self.make_dialog(custom, favorites, load_character_entries(self.gifs_dir, custom))
            emitted = []
            dialog.rotateSettingsChanged.connect(lambda enabled, seconds: emitted.append((enabled, seconds)))
            try:
                self.assertFalse(dialog._rotate_check.isChecked())
                self.assertEqual(dialog._rotate_spin.value(), 10)
                self.assertEqual(dialog._rotate_spin.minimum(), 3)
                self.assertEqual(dialog._rotate_spin.maximum(), 3600)
                self.assertEqual(dialog._rotate_spin.suffix(), " 秒")

                dialog._rotate_check.setChecked(True)
                self.assertEqual(emitted, [(True, 10)])
                dialog._rotate_spin.setValue(25)
                self.assertEqual(emitted[-1], (True, 25))
                self.assertEqual(len(emitted), 2)
                # 设置相同值不重复发信号
                dialog._on_rotate_controls_changed()
                self.assertEqual(len(emitted), 2)
                dialog._rotate_check.setChecked(False)
                self.assertEqual(emitted[-1], (False, 25))
            finally:
                dialog.close()

            enabled_dialog = CharacterGalleryDialog(
                load_character_entries(self.gifs_dir, custom),
                custom_dir=custom,
                favorites_path=favorites,
                rotate_enabled=True,
                rotate_seconds=99999,
            )
            try:
                self.assertTrue(enabled_dialog._rotate_check.isChecked())
                self.assertEqual(enabled_dialog._rotate_spin.value(), 3600)
            finally:
                enabled_dialog.close()
    def test_pet_window_rotate_settings_drive_timer(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            favorites = Path(tmp) / "favorites.json"
            with mock.patch("lulu_pet.pet_window.user_favorites_path", return_value=favorites):
                window = PetWindow(PetController(AssetManager(None)), default_settings())
                try:
                    self.assertFalse(window.settings.favorite_rotate_enabled)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 10)
                    self.assertFalse(window._favorite_rotate_timer.isActive())

                    window._on_gallery_rotate_settings_changed(True, 12)
                    self.assertTrue(window.settings.favorite_rotate_enabled)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 12)
                    self.assertTrue(window._favorite_rotate_timer.isActive())
                    self.assertEqual(window._favorite_rotate_timer.interval(), 12000)

                    window._on_gallery_rotate_settings_changed(True, 0)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 3)
                    self.assertEqual(window._favorite_rotate_timer.interval(), 3000)

                    window._on_gallery_rotate_settings_changed(True, 99999)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 3600)
                    self.assertEqual(window._favorite_rotate_timer.interval(), 3600000)

                    window._on_gallery_rotate_settings_changed(False, 15)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 15)
                    self.assertFalse(window._favorite_rotate_timer.isActive())
                finally:
                    window.close()

    def test_pet_window_rotates_favorites_in_order_and_skips_rest(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom = Path(tmp) / "characters"
            mine = write_test_image(custom / "mine.png", "#FF8800")
            favorites = Path(tmp) / "favorites.json"
            favorites.write_text(
                json.dumps({"favorites": ["mine.png", "640 (1).gif"]}),
                encoding="utf-8",
            )
            with mock.patch("lulu_pet.pet_window.user_favorites_path", return_value=favorites), mock.patch(
                "lulu_pet.pet_window.user_characters_dir", return_value=custom
            ):
                window = PetWindow(PetController(AssetManager(None)), default_settings())
                try:
                    # 当前形象不在收藏里 → 先切到最近喜欢的第一个
                    window._set_body_character(self.gifs_dir / "qq_lulu_12.gif", save=False)
                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"], mine)
                    self.assertEqual(window.settings.character_file, "mine.png")

                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"].name, "640 (1).gif")

                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"], mine)

                    # 休息模式不打扰
                    window._enter_rest_mode()
                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"], mine)
                    window._leave_rest_mode()

                    # 只有一张收藏时不反复重载
                    favorites.write_text(json.dumps({"favorites": ["640 (1).gif"]}), encoding="utf-8")
                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"].name, "640 (1).gif")
                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"].name, "640 (1).gif")

                    # 没有收藏时不动
                    favorites.write_text(json.dumps({"favorites": []}), encoding="utf-8")
                    window._rotate_favorite_character()
                    self.assertEqual(window._character_assets["body"].name, "640 (1).gif")
                finally:
                    window.close()

    def test_open_gallery_passes_rotate_settings_and_applies_changes(self):
        from PySide6.QtCore import QObject, Signal

        import lulu_pet.pet_window as pet_window_module

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            custom = Path(tmp) / "characters"
            write_test_image(custom / "mine.png", "#FF8800")
            favorites = Path(tmp) / "favorites.json"
            captured = {}

            class StubDialog(QObject):
                characterChosen = Signal(str)
                rotateSettingsChanged = Signal(bool, int)

                def __init__(self, entries, current_file=None, parent=None, **kwargs):
                    super().__init__()
                    captured.update(kwargs)
                    captured["count"] = len(entries)

                def exec(self):
                    self.rotateSettingsChanged.emit(True, 18)
                    return 0

            with mock.patch("lulu_pet.pet_window.user_favorites_path", return_value=favorites), mock.patch(
                "lulu_pet.pet_window.user_characters_dir", return_value=custom
            ), mock.patch(
                "lulu_pet.pet_window.migrate_legacy_gallery_data"
            ), mock.patch.object(
                pet_window_module, "CharacterGalleryDialog", StubDialog
            ):
                window = PetWindow(PetController(AssetManager(None)), default_settings())
                try:
                    window.open_character_gallery()
                    self.assertEqual(captured["count"], 139)
                    self.assertFalse(captured["rotate_enabled"])
                    self.assertEqual(captured["rotate_seconds"], 10)
                    self.assertTrue(window.settings.favorite_rotate_enabled)
                    self.assertEqual(window.settings.favorite_rotate_seconds, 18)
                    self.assertTrue(window._favorite_rotate_timer.isActive())
                    self.assertEqual(window._favorite_rotate_timer.interval(), 18000)
                finally:
                    window.close()


if __name__ == "__main__":
    unittest.main()
