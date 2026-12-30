import contextlib
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("release_script", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(release)


def make_fake_project(base: Path, project_version: str = "1.25", dist_version: str | None = None) -> Path:
    dist_version = dist_version or project_version
    root = base / "proj"
    (root / "lulu_pet").mkdir(parents=True)
    (root / "VERSION").write_bytes(f"{project_version}\n".encode("utf-8"))
    (root / "lulu_pet" / "__init__.py").write_bytes(
        f'"""Lulu capybara desktop pet."""\n\n__version__ = "{project_version}"\n'.encode("utf-8")
    )
    (root / "pyproject.toml").write_bytes(
        f'[project]\nname = "lulu-desktop-pet"\nversion = "{project_version}"\n'.encode("utf-8")
    )

    dist_app = root / f"dist_v{dist_version.replace('.', '')}" / "LuluDesktopPet"
    config_dir = dist_app / "_internal" / "config"
    (config_dir / "characters").mkdir(parents=True)
    (config_dir / "characters" / "mine.gif").write_bytes(b"gif")
    (config_dir / "settings.json").write_text('{"contract_name": "cc"}', encoding="utf-8")
    (config_dir / "settings.json.tmp").write_text("tmp", encoding="utf-8")
    (config_dir / "character_favorites.json").write_text("[]", encoding="utf-8")
    (config_dir / "lan.json").write_text("{}", encoding="utf-8")
    (config_dir / "focus_records.json").write_text("{}", encoding="utf-8")
    (config_dir / "care_state.json").write_text("{}", encoding="utf-8")
    (config_dir / "keep.txt").write_text("keep", encoding="utf-8")
    (dist_app / "_internal" / "assets").mkdir(parents=True)
    (dist_app / "_internal" / "assets" / "a.gif").write_bytes(b"gifdata")
    (dist_app / "LuluDesktopPet.exe").write_bytes(b"exe")

    updater_dir = root / "dist_updater"
    updater_dir.mkdir()
    (updater_dir / "LuluUpdater.exe").write_bytes(b"updater")
    return root


class ReleaseScriptTests(unittest.TestCase):
    def test_normalize_version(self):
        self.assertEqual(release.normalize_version("v1.26"), "1.26")
        self.assertEqual(release.normalize_version(" 1.26.1 "), "1.26.1")
        for bad in ("", "abc", "1..2", "1.26-beta", "v"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                release.normalize_version(bad)

    def test_write_version_updates_three_files_with_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_project(Path(tmp), "1.25")

            release.write_version(root, "1.26")

            self.assertEqual(set(release.read_versions(root).values()), {"1.26"})
            self.assertEqual((root / "VERSION").read_bytes(), b"1.26\n")
            for relative in ("VERSION", "lulu_pet/__init__.py", "pyproject.toml"):
                self.assertNotIn(b"\r\n", (root / relative).read_bytes(), relative)
            self.assertIn('name = "lulu-desktop-pet"', (root / "pyproject.toml").read_text(encoding="utf-8"))

    def test_sanitize_config_removes_personal_data_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_dir = make_fake_project(Path(tmp)) / "dist_v125" / "LuluDesktopPet" / "_internal" / "config"

            release.sanitize_config(config_dir)

            self.assertFalse((config_dir / "characters").exists())
            for name in (
                "settings.json",
                "settings.json.tmp",
                "character_favorites.json",
                "lan.json",
                "focus_records.json",
                "care_state.json",
            ):
                self.assertFalse((config_dir / name).exists(), name)
            self.assertTrue((config_dir / "keep.txt").is_file())

    def test_main_bumps_version_stages_sanitizes_and_writes_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = make_fake_project(base, project_version="1.25", dist_version="1.26")
            release_dir = base / "release"
            buffer = io.StringIO()

            with contextlib.redirect_stdout(buffer):
                code = release.main(
                    [
                        "--version",
                        "1.26",
                        "--skip-tests",
                        "--skip-build",
                        "--no-friend-zip",
                        "--notes",
                        "测试说明",
                        "--release-dir",
                        str(release_dir),
                    ],
                    root=root,
                )

            self.assertEqual(code, 0)
            self.assertEqual(set(release.read_versions(root).values()), {"1.26"})

            zip_path = release_dir / "LuluDesktopPet-v1.26.zip"
            self.assertTrue(zip_path.is_file())
            self.assertFalse((release_dir / release.FRIEND_ZIP_NAME).exists())
            with zipfile.ZipFile(zip_path) as archive:
                names = archive.namelist()
            self.assertTrue(all(name.startswith("LuluDesktopPet/") for name in names))
            self.assertIn("LuluDesktopPet/LuluUpdater.exe", names)
            self.assertIn("LuluDesktopPet/_internal/config/keep.txt", names)
            for unwanted in (
                "LuluDesktopPet/_internal/config/settings.json",
                "LuluDesktopPet/_internal/config/lan.json",
                "LuluDesktopPet/_internal/config/focus_records.json",
                "LuluDesktopPet/_internal/config/characters/mine.gif",
            ):
                self.assertNotIn(unwanted, names)

            manifest = json.loads((release_dir / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], "1.26")
            self.assertEqual(manifest["size"], zip_path.stat().st_size)
            self.assertEqual(manifest["sha256"], hashlib.sha256(zip_path.read_bytes()).hexdigest())
            self.assertEqual(manifest["notes"], "测试说明")
            self.assertIn("/releases/download/v1.26/LuluDesktopPet-v1.26.zip", manifest["url"])

    def test_main_without_version_uses_version_file_and_copies_friend_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = make_fake_project(base, project_version="1.25")
            release_dir = base / "release"
            buffer = io.StringIO()

            with contextlib.redirect_stdout(buffer):
                code = release.main(
                    ["--skip-tests", "--skip-build", "--release-dir", str(release_dir)],
                    root=root,
                )

            self.assertEqual(code, 0)
            self.assertTrue((release_dir / release.FRIEND_ZIP_NAME).is_file())
            manifest = json.loads((release_dir / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], "1.25")

    def test_main_stops_when_version_is_inconsistent_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_project(Path(tmp), "1.25")
            (root / "pyproject.toml").write_bytes(b'[project]\nversion = "1.24"\n')
            with self.assertRaises(RuntimeError):
                release.main(["--skip-tests", "--skip-build", "--release-dir", str(Path(tmp) / "release")], root=root)


if __name__ == "__main__":
    unittest.main()