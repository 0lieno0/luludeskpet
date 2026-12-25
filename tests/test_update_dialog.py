import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog

from lulu_pet.assets import AssetManager
from lulu_pet.controller import PetController
from lulu_pet.pet_window import PetWindow
import lulu_pet.pet_window as pet_window_module
from lulu_pet.update_dialog import UpdateDialog
import lulu_pet.update_dialog as update_dialog_module
from tests.test_menus import default_settings
from tests.test_updater import LocalServer, make_update_zip, sha256_of


def wait_until(predicate, app, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


class UpdateDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _serve_manifest(self, root: Path, manifest: dict) -> None:
        (root / "latest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    def test_up_to_date_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.03",
                        "url": f"{server.base_url}/LuluDesktopPet-1.03.zip",
                        "sha256": "a" * 64,
                        "size": 10,
                    },
                )
                dialog = UpdateDialog("1.03", f"{server.base_url}/latest.json", updates_root=root / "updates")
                dialog.show()
                try:
                    self.assertTrue(wait_until(lambda: dialog.state == "up_to_date", self.app))
                    self.assertIn("已是最新版本", dialog.status_label.text())
                    self.assertTrue(dialog.primary_button.isHidden())
                finally:
                    dialog.reject()

    def test_available_shows_notes_size_and_buttons(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.04",
                        "url": f"{server.base_url}/LuluDesktopPet-1.04.zip",
                        "sha256": "a" * 64,
                        "size": 120 * 1024 * 1024,
                        "notes": "新增自动检查更新",
                    },
                )
                dialog = UpdateDialog("1.03", f"{server.base_url}/latest.json", updates_root=root / "updates")
                dialog.show()
                try:
                    self.assertTrue(wait_until(lambda: dialog.state == "available", self.app))
                    self.assertIn("发现新版本 v1.04", dialog.status_label.text())
                    self.assertIn("新增自动检查更新", dialog.notes_label.text())
                    self.assertIn("120.0 MB", dialog.notes_label.text())
                    self.assertFalse(dialog.primary_button.isHidden())
                    self.assertEqual(dialog.primary_button.text(), "立即更新")
                    self.assertEqual(dialog.secondary_button.text(), "稍后")
                    self.assertNotEqual(dialog.result(), int(QDialog.DialogCode.Accepted))
                finally:
                    dialog.reject()

    def test_click_update_downloads_verifies_extracts_and_accepts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "LuluDesktopPet-1.04.zip", version="1.04")
            digest = sha256_of(zip_path)
            size = zip_path.stat().st_size
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.04",
                        "url": f"{server.base_url}/LuluDesktopPet-1.04.zip",
                        "sha256": digest,
                        "size": size,
                        "notes": "测试更新",
                    },
                )
                dialog = UpdateDialog("1.03", f"{server.base_url}/latest.json", updates_root=root / "updates")
                dialog.show()
                try:
                    self.assertTrue(wait_until(lambda: dialog.state == "available", self.app))
                    dialog.primary_button.click()
                    self.assertTrue(wait_until(lambda: dialog.state == "ready", self.app, timeout=15))
                    self.assertEqual(dialog.result(), int(QDialog.DialogCode.Accepted))
                    self.assertIsNotNone(dialog.staged_dir)
                    self.assertTrue((dialog.staged_dir / "LuluDesktopPet.exe").is_file())
                    self.assertTrue((dialog.staged_dir / "LuluUpdater.exe").is_file())
                    self.assertTrue((dialog.staged_dir / "_internal" / "config" / "settings.json").is_file())
                    self.assertEqual(dialog.info.version, "1.04")
                    self.assertFalse((root / "updates" / "v1.04" / "LuluDesktopPet-1.04.zip.part").exists())
                finally:
                    dialog.reject()

    def test_404_shows_error_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            with LocalServer(serve) as server:
                dialog = UpdateDialog("1.03", f"{server.base_url}/missing.json", updates_root=root / "updates")
                dialog.show()
                try:
                    self.assertTrue(wait_until(lambda: dialog.state == "error", self.app))
                    self.assertIn("404", dialog.status_label.text())
                    self.assertFalse(dialog.primary_button.isHidden())
                    self.assertEqual(dialog.primary_button.text(), "重试")
                    self.assertEqual(dialog.secondary_button.text(), "关闭")
                finally:
                    dialog.reject()

    def test_bad_sha_shows_error_and_cleans_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "LuluDesktopPet-1.04.zip", version="1.04")
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.04",
                        "url": f"{server.base_url}/LuluDesktopPet-1.04.zip",
                        "sha256": "0" * 64,
                        "size": zip_path.stat().st_size,
                    },
                )
                dialog = UpdateDialog("1.03", f"{server.base_url}/latest.json", updates_root=root / "updates")
                dialog.show()
                try:
                    self.assertTrue(wait_until(lambda: dialog.state == "available", self.app))
                    dialog.primary_button.click()
                    self.assertTrue(wait_until(lambda: dialog.state == "error", self.app))
                    self.assertIn("SHA256", dialog.status_label.text())
                    self.assertEqual(dialog.primary_button.text(), "重试")
                    self.assertIsNone(dialog.staged_dir)
                    self.assertFalse((root / "updates" / "v1.04" / "LuluDesktopPet-1.04.zip.part").exists())
                    self.assertFalse((root / "updates" / "v1.04" / "LuluDesktopPet-1.04.zip").exists())
                finally:
                    dialog.reject()

    def test_invalid_manifest_url_fails_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            dialog = UpdateDialog("1.03", "not-a-url", updates_root=Path(tmp) / "updates", auto_start=False)
            dialog.show()
            try:
                dialog.start_check()
                self.assertEqual(dialog.state, "error")
                self.assertIn("更新地址无效", dialog.status_label.text())
            finally:
                dialog.reject()

    def test_check_falls_back_to_mirror_after_network_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.03",
                        "url": f"{server.base_url}/LuluDesktopPet-1.03.zip",
                        "sha256": "a" * 64,
                        "size": 10,
                    },
                )
                good = f"{server.base_url}/latest.json"
                bad = "http://127.0.0.1:1/latest.json"
                with mock.patch.object(update_dialog_module, "mirror_urls", return_value=[bad, good]):
                    dialog = UpdateDialog(
                        "1.03",
                        "https://github.com/0lieno0/luludeskpet/releases/latest/download/latest.json",
                        updates_root=root / "updates",
                    )
                    dialog.show()
                    try:
                        self.assertTrue(wait_until(lambda: dialog.state == "up_to_date", self.app, timeout=15))
                        self.assertEqual(dialog._check_index, 1)
                    finally:
                        dialog.reject()

    def test_download_falls_back_to_mirror_after_network_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "LuluDesktopPet-1.04.zip", version="1.04")
            digest = sha256_of(zip_path)
            size = zip_path.stat().st_size
            with LocalServer(serve) as server:
                self._serve_manifest(
                    serve,
                    {
                        "version": "1.04",
                        "url": "https://github.com/0lieno0/luludeskpet/releases/download/v1.04/LuluDesktopPet-1.04.zip",
                        "sha256": digest,
                        "size": size,
                    },
                )
                manifest_url = f"{server.base_url}/latest.json"
                bad_zip = "http://127.0.0.1:1/LuluDesktopPet-1.04.zip"
                good_zip = f"{server.base_url}/LuluDesktopPet-1.04.zip"

                def fake_mirror_urls(url, **kwargs):
                    if url.endswith("latest.json"):
                        return [url]
                    return [bad_zip, good_zip]

                with mock.patch.object(update_dialog_module, "mirror_urls", side_effect=fake_mirror_urls):
                    dialog = UpdateDialog("1.03", manifest_url, updates_root=root / "updates")
                    dialog.show()
                    try:
                        self.assertTrue(wait_until(lambda: dialog.state == "available", self.app))
                        dialog.primary_button.click()
                        self.assertTrue(wait_until(lambda: dialog.state == "ready", self.app, timeout=15))
                        self.assertEqual(dialog._download_index, 1)
                        self.assertIsNotNone(dialog.staged_dir)
                        self.assertTrue((dialog.staged_dir / "LuluDesktopPet.exe").is_file())
                    finally:
                        dialog.reject()


class UpdateMenuIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_menu_check_update_opens_dialog_and_installs_when_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / "updates" / "v1.04" / "extracted" / "LuluDesktopPet"
            version_dir = Path(tmp) / "updates" / "v1.04"
            calls = []

            class StubDialog:
                def __init__(self, current_version, manifest_url, parent=None):
                    calls.append((current_version, manifest_url))
                    self.staged_dir = staged
                    self.version_dir = version_dir

                def exec(self):
                    return int(QDialog.DialogCode.Accepted)

            window = PetWindow(PetController(AssetManager(None)), default_settings())
            try:
                with mock.patch.object(pet_window_module, "UpdateDialog", StubDialog), mock.patch.object(
                    pet_window_module, "manifest_url", return_value="https://example.com/latest.json"
                ), mock.patch.object(window, "_install_update") as install:
                    window.check_for_updates()
                self.assertEqual(calls, [(pet_window_module.__version__, "https://example.com/latest.json")])
                install.assert_called_once_with(staged, version_dir)
            finally:
                window.close()

    def test_menu_check_update_cancel_does_not_install(self):
        class StubDialog:
            def __init__(self, *args, **kwargs):
                self.staged_dir = Path("unused")
                self.version_dir = None

            def exec(self):
                return int(QDialog.DialogCode.Rejected)

        window = PetWindow(PetController(AssetManager(None)), default_settings())
        try:
            with mock.patch.object(pet_window_module, "UpdateDialog", StubDialog), mock.patch.object(
                window, "_install_update"
            ) as install:
                window.check_for_updates()
            install.assert_not_called()
        finally:
            window.close()

    def test_dialog_can_be_dragged_by_mouse(self):
        dialog = UpdateDialog("1.03", "not-a-url", auto_start=False)
        dialog.show()
        self.app.processEvents()
        start = dialog.pos()
        local = QPoint(24, 12)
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
        global_end = QPointF(global_start.x() + 35, global_start.y() - 20)
        QApplication.sendEvent(
            dialog,
            QMouseEvent(
                QEvent.MouseMove,
                QPointF(local.x() + 35, local.y() - 20),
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
                QPointF(local.x() + 35, local.y() - 20),
                global_end,
                Qt.LeftButton,
                Qt.NoButton,
                Qt.NoModifier,
            ),
        )
        self.app.processEvents()
        self.assertEqual(dialog.pos() - start, QPoint(35, -20))
        dialog.close()

    def test_install_update_launches_helper_and_quits_when_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install_dir = root / "LuluDesktopPet"
            install_dir.mkdir()
            staged = root / "updates" / "v1.04" / "extracted" / "LuluDesktopPet"
            staged.mkdir(parents=True)
            updates = root / "cache" / "updates"
            window = PetWindow(PetController(AssetManager(None)), default_settings())
            fake_app = mock.Mock()
            try:
                with mock.patch.object(pet_window_module.sys, "frozen", True, create=True), mock.patch.object(
                    pet_window_module, "project_root", return_value=install_dir
                ), mock.patch.object(pet_window_module, "updates_dir", return_value=updates), mock.patch.object(
                    pet_window_module, "launch_updater"
                ) as launch, mock.patch.object(
                    pet_window_module.QApplication, "instance", return_value=fake_app
                ):
                    window._install_update(staged, root / "updates" / "v1.04")
                launch.assert_called_once_with(
                    install_dir / "LuluUpdater.exe",
                    install_dir,
                    staged,
                    updates,
                    os.getpid(),
                    cleanup_dir=root / "updates" / "v1.04",
                )
                fake_app.quit.assert_called_once()
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
