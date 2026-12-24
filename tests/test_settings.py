import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from lulu_pet import paths
from lulu_pet.settings import DEFAULT_SETTINGS, SettingsStore, migrate_legacy_settings


class SettingsStoreTests(unittest.TestCase):
    def test_missing_settings_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "missing.json")

            settings = store.load()

            self.assertEqual(settings.window_size, tuple(DEFAULT_SETTINGS["window_size"]))
            self.assertTrue(settings.always_on_top)
            self.assertFalse(settings.autostart)

    def test_invalid_settings_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("{bad json", encoding="utf-8")
            store = SettingsStore(path)

            settings = store.load()

            self.assertEqual(settings.speech_interval_seconds, DEFAULT_SETTINGS["speech_interval_seconds"])

    def test_partial_settings_merge_with_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"always_on_top": False, "window_size": [260, 220]}), encoding="utf-8")
            store = SettingsStore(path)

            settings = store.load()

            self.assertFalse(settings.always_on_top)
            self.assertEqual(settings.window_size, (260, 220))
            self.assertTrue(settings.edge_snap)
            self.assertEqual(settings.motion_speed_percent, DEFAULT_SETTINGS["motion_speed_percent"])

    def test_motion_speed_percent_is_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"motion_speed_percent": 140}), encoding="utf-8")
            store = SettingsStore(path)

            settings = store.load()

            self.assertEqual(settings.motion_speed_percent, 140)

    def test_contract_name_defaults_to_shouting_for_old_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"always_on_top": False}), encoding="utf-8")
            store = SettingsStore(path)

            settings = store.load()

            self.assertEqual(settings.contract_name, "shouting")

    def test_invalid_contract_name_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"contract_name": "   "}), encoding="utf-8")
            store = SettingsStore(path)

            settings = store.load()

            self.assertEqual(settings.contract_name, "shouting")

    def test_save_writes_contract_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            settings = store.load()
            settings = type(settings)(
                window_size=settings.window_size,
                always_on_top=settings.always_on_top,
                speech_interval_seconds=settings.speech_interval_seconds,
                edge_snap=settings.edge_snap,
                autostart=settings.autostart,
                motion_speed_percent=settings.motion_speed_percent,
                contract_name="露露",
            )

            store.save(settings)

            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["contract_name"], "露露")

    def test_character_file_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            settings = store.load()
            settings = type(settings)(
                window_size=settings.window_size,
                always_on_top=settings.always_on_top,
                speech_interval_seconds=settings.speech_interval_seconds,
                edge_snap=settings.edge_snap,
                autostart=settings.autostart,
                motion_speed_percent=settings.motion_speed_percent,
                contract_name=settings.contract_name,
                character_file="640 (1).gif",
            )

            store.save(settings)
            reloaded = store.load()

            self.assertEqual(reloaded.character_file, "640 (1).gif")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["character_file"], "640 (1).gif")

    def test_old_settings_without_character_file_default_to_126(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"contract_name": "小露"}), encoding="utf-8")

            settings = SettingsStore(path).load()

            self.assertEqual(settings.character_file, "qq_lulu_12.gif")
            self.assertEqual(settings.contract_name, "小露")

    def test_invalid_character_file_returns_default(self):
        for value in ("", "   ", None, 123, "../../evil.gif", "sub/a.gif", "not-a-gif.txt", r"a\b.gif"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "settings.json"
                path.write_text(json.dumps({"character_file": value}), encoding="utf-8")

                settings = SettingsStore(path).load()

                self.assertEqual(settings.character_file, "qq_lulu_12.gif")

    def test_migrate_legacy_settings_copies_once_and_keeps_existing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            legacy = tmp_path / "legacy" / "settings.json"
            legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps({"contract_name": "cc", "character_file": "640 (1).gif"}), encoding="utf-8")
            target = tmp_path / "user" / "settings.json"

            self.assertTrue(migrate_legacy_settings(target, legacy))
            self.assertTrue(target.is_file())
            self.assertEqual(SettingsStore(target).load().contract_name, "cc")
            self.assertEqual(SettingsStore(target).load().character_file, "640 (1).gif")

            # 目标已存在时不再被旧配置覆盖
            self.assertFalse(migrate_legacy_settings(target, legacy))
            self.assertEqual(SettingsStore(target).load().contract_name, "cc")

    def test_migrate_legacy_settings_ignores_missing_legacy_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "user" / "settings.json"

            self.assertFalse(migrate_legacy_settings(target, Path(tmp) / "missing.json"))
            self.assertFalse(target.exists())

    def test_frozen_build_stores_user_settings_under_appdata(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(paths.sys, "frozen", True, create=True), mock.patch.dict(
            os.environ, {"APPDATA": tmp}
        ):
            self.assertEqual(paths.user_settings_path(), Path(tmp) / "LuluDesktopPet" / "settings.json")

    def test_source_run_keeps_settings_in_project_config(self):
        with mock.patch.dict(os.environ, {"APPDATA": "Z:/should-not-be-used"}, clear=False):
            self.assertEqual(paths.user_settings_path(), paths.project_root() / "config" / "settings.json")

    def test_frozen_build_stores_updates_under_localappdata(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(paths.sys, "frozen", True, create=True), mock.patch.dict(
            os.environ, {"LOCALAPPDATA": tmp}
        ):
            self.assertEqual(paths.updates_dir(), Path(tmp) / "LuluDesktopPet" / "updates")

    def test_source_run_updates_cache_stays_in_project(self):
        self.assertEqual(paths.updates_dir(), paths.project_root() / ".lulu_updates" / "updates")

    def test_favorite_rotate_settings_default_clamp_and_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            path.write_text(json.dumps({"always_on_top": True}), encoding="utf-8")
            settings = store.load()
            self.assertFalse(settings.favorite_rotate_enabled)
            self.assertEqual(settings.favorite_rotate_seconds, 10)

            path.write_text(
                json.dumps({"favorite_rotate_enabled": True, "favorite_rotate_seconds": 25}),
                encoding="utf-8",
            )
            settings = store.load()
            self.assertTrue(settings.favorite_rotate_enabled)
            self.assertEqual(settings.favorite_rotate_seconds, 25)

            store.save(replace(settings, favorite_rotate_enabled=False, favorite_rotate_seconds=99999))
            reloaded = store.load()
            self.assertFalse(reloaded.favorite_rotate_enabled)
            self.assertEqual(reloaded.favorite_rotate_seconds, 3600)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(saved["favorite_rotate_enabled"])
            self.assertEqual(saved["favorite_rotate_seconds"], 3600)

            path.write_text(json.dumps({"favorite_rotate_seconds": 1}), encoding="utf-8")
            self.assertEqual(store.load().favorite_rotate_seconds, 3)
            path.write_text(json.dumps({"favorite_rotate_seconds": "abc"}), encoding="utf-8")
            self.assertEqual(store.load().favorite_rotate_seconds, 10)


if __name__ == "__main__":
    unittest.main()
