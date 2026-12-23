import hashlib
import json
import shutil
import threading
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from lulu_pet import update_helper
from lulu_pet.updater import (
    UpdateCancelled,
    UpdateError,
    UpdateInfo,
    download_update,
    extract_update,
    fetch_manifest,
    is_newer_version,
    launch_updater,
    parse_manifest,
    parse_version,
    stage_update,
)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass


class LocalServer:
    def __init__(self, directory: Path):
        handler = partial(QuietHandler, directory=str(directory))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"


def make_update_zip(path: Path, version: str = "1.04", extra: dict[str, str] | None = None) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("LuluDesktopPet/LuluDesktopPet.exe", f"exe-{version}")
        archive.writestr("LuluDesktopPet/LuluUpdater.exe", "updater")
        archive.writestr("LuluDesktopPet/_internal/config/settings.json", "{}")
        archive.writestr("LuluDesktopPet/_internal/assets/version.txt", version)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return path


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class VersionAndManifestTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertEqual(parse_version("v1.04"), (1, 4))
        self.assertTrue(is_newer_version("1.04", "1.03"))
        self.assertTrue(is_newer_version("1.10", "1.9"))
        self.assertTrue(is_newer_version("2.0", "1.99"))
        self.assertFalse(is_newer_version("1.03", "1.03"))
        self.assertFalse(is_newer_version("1.02", "1.03"))
        with self.assertRaises(UpdateError):
            parse_version("abc")

    def test_parse_manifest_valid_and_invalid(self):
        raw = json.dumps(
            {
                "version": "1.04",
                "url": "https://example.com/LuluDesktopPet-1.04.zip",
                "sha256": "A" * 64,
                "size": 123,
                "notes": "修复若干问题",
            }
        ).encode("utf-8")
        info = parse_manifest(raw)
        self.assertEqual(info.version, "1.04")
        self.assertEqual(info.sha256, "a" * 64)
        self.assertEqual(info.size, 123)
        self.assertEqual(info.notes, "修复若干问题")

        for bad in (
            {},
            {"version": "x.y", "url": "https://e.com/a.zip", "sha256": "a" * 64},
            {"version": "1.0", "url": "ftp://e.com/a.zip", "sha256": "a" * 64},
            {"version": "1.0", "url": "https://e.com/a.zip", "sha256": "z" * 64},
            {"version": "1.0", "url": "https://e.com/a.zip", "sha256": "a" * 64, "size": True},
            "not json",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(UpdateError):
                    parse_manifest(bad)

    def test_fetch_manifest_from_http_server_and_404(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {
                "version": "1.04",
                "url": "http://example.com/a.zip",
                "sha256": "b" * 64,
                "size": 10,
            }
            (root / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with LocalServer(root) as server:
                info = fetch_manifest(server.base_url + "/latest.json")
                self.assertEqual(info.version, "1.04")
                with self.assertRaises(UpdateError) as ctx:
                    fetch_manifest(server.base_url + "/missing.json")
                self.assertIn("404", str(ctx.exception))

    def test_fetch_manifest_rejects_placeholder_url(self):
        with self.assertRaises(UpdateError):
            fetch_manifest("https://github.com/OWNER/REPO/releases/latest/download/latest.json")


class DownloadAndExtractTests(unittest.TestCase):
    def test_stage_update_download_verify_and_extract(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "LuluDesktopPet-1.04.zip")
            info = UpdateInfo(
                version="1.04",
                url="https://example.com/LuluDesktopPet-1.04.zip",
                sha256=sha256_of(zip_path),
                size=zip_path.stat().st_size,
            )
            events = []
            with LocalServer(serve) as server:
                local_info = UpdateInfo(
                    version=info.version,
                    url=f"{server.base_url}/LuluDesktopPet-1.04.zip",
                    sha256=info.sha256,
                    size=info.size,
                )
                staged, version_dir = stage_update(local_info, root / "updates", progress=lambda d, t: events.append((d, t)))
            self.assertEqual(staged.name, "LuluDesktopPet")
            self.assertTrue((staged / "LuluDesktopPet.exe").is_file())
            self.assertTrue((staged / "LuluUpdater.exe").is_file())
            self.assertEqual((staged / "_internal" / "assets" / "version.txt").read_text(encoding="utf-8"), "1.04")
            self.assertEqual(version_dir, root / "updates" / "v1.04")
            self.assertEqual(events[-1][0], info.size)
            self.assertFalse((version_dir / "LuluDesktopPet-1.04.zip.part").exists())

    def test_download_rejects_bad_sha_and_leaves_no_partial(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "update.zip")
            with LocalServer(serve) as server:
                info = UpdateInfo(
                    version="1.04",
                    url=f"{server.base_url}/update.zip",
                    sha256="0" * 64,
                    size=zip_path.stat().st_size,
                )
                with self.assertRaises(UpdateError) as ctx:
                    download_update(info, root / "dl")
            self.assertIn("SHA256", str(ctx.exception))
            self.assertEqual(list((root / "dl").iterdir()), [])

    def test_download_can_be_cancelled(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            serve = root / "serve"
            serve.mkdir()
            zip_path = make_update_zip(serve / "update.zip")
            cancelled = threading.Event()
            cancelled.set()
            with LocalServer(serve) as server:
                info = UpdateInfo(
                    version="1.04",
                    url=f"{server.base_url}/update.zip",
                    sha256=sha256_of(zip_path),
                    size=zip_path.stat().st_size,
                )
                with self.assertRaises(UpdateCancelled):
                    download_update(info, root / "dl", cancelled=cancelled)
            self.assertEqual(list((root / "dl").iterdir()), [])

    def test_extract_rejects_zip_slip_and_wrong_structure(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evil = root / "evil.zip"
            with zipfile.ZipFile(evil, "w") as archive:
                archive.writestr("../evil.txt", "x")
                archive.writestr("LuluDesktopPet/LuluDesktopPet.exe", "x")
                archive.writestr("LuluDesktopPet/LuluUpdater.exe", "x")
                archive.writestr("LuluDesktopPet/_internal/a", "x")
            with self.assertRaises(UpdateError):
                extract_update(evil, root / "out")
            self.assertFalse((root / "evil.txt").exists())
            self.assertFalse((root / "out").exists())

            incomplete = root / "incomplete.zip"
            with zipfile.ZipFile(incomplete, "w") as archive:
                archive.writestr("LuluDesktopPet/LuluDesktopPet.exe", "x")
                archive.writestr("LuluDesktopPet/_internal/a", "x")
            with self.assertRaises(UpdateError):
                extract_update(incomplete, root / "out2")

    def test_launch_updater_copies_helper_and_passes_arguments(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = root / "install" / "LuluDesktopPet"
            install.mkdir(parents=True)
            staged = root / "updates" / "v1.04" / "extracted" / "LuluDesktopPet"
            staged.mkdir(parents=True)
            helper = install / "LuluUpdater.exe"
            helper.write_bytes(b"helper")
            with mock.patch("lulu_pet.updater.subprocess.Popen") as popen:
                launch_updater(helper, install, staged, root / "cache", parent_pid=4321, cleanup_dir=root / "updates" / "v1.04")
            args = popen.call_args.args[0]
            self.assertTrue(args[0].endswith("LuluUpdater.exe"))
            self.assertIn("--install-dir", args)
            self.assertIn(str(install), args)
            self.assertIn(str(staged), args)
            self.assertIn("4321", args)
            self.assertIn("--cleanup-dir", args)
            self.assertTrue((root / "cache" / "runner" / "LuluUpdater.exe").is_file())
            self.assertNotEqual(Path(args[0]), helper)


class UpdateHelperTests(unittest.TestCase):
    def _make_install(self, root: Path) -> tuple[Path, Path]:
        install = root / "program" / "LuluDesktopPet"
        staged = root / "updates" / "LuluDesktopPet"
        install.mkdir(parents=True)
        (install / "LuluDesktopPet.exe").write_text("old", encoding="utf-8")
        (install / "old-only.txt").write_text("old", encoding="utf-8")
        staged.mkdir(parents=True)
        (staged / "LuluDesktopPet.exe").write_text("new", encoding="utf-8")
        (staged / "LuluUpdater.exe").write_text("updater", encoding="utf-8")
        (staged / "_internal").mkdir()
        (staged / "_internal" / "new.txt").write_text("new", encoding="utf-8")
        return install, staged

    def test_apply_staged_update_swaps_directory_and_keeps_backup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)
            log = root / "update.log"
            backup = update_helper.apply_staged_update(install, staged, log_path=log)
            self.assertTrue(backup.is_dir())
            self.assertEqual((backup / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")
            self.assertTrue((backup / "old-only.txt").is_file())
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "new")
            self.assertTrue((install / "_internal" / "new.txt").is_file())
            self.assertFalse((install / "old-only.txt").exists())
            self.assertIn("替换开始", log.read_text(encoding="utf-8"))

    def test_apply_failure_rolls_back_old_install(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)
            with mock.patch("lulu_pet.update_helper.shutil.copytree", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    update_helper.apply_staged_update(install, staged)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")
            self.assertTrue((install / "old-only.txt").is_file())
            self.assertFalse(install.with_name(install.name + ".old").exists())

    def test_run_update_cleans_backup_staging_and_launches_new_exe(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)
            cleanup_dir = root / "updates"
            launched = []
            with mock.patch("lulu_pet.update_helper.relaunch_entry", side_effect=lambda d, e: launched.append((Path(d), e))):
                self.assertTrue(update_helper.run_update(install, staged, cleanup_dir=cleanup_dir))
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "new")
            self.assertEqual(launched, [(install, "LuluDesktopPet.exe")])
            self.assertFalse(install.with_name(install.name + ".old").exists())
            self.assertFalse(cleanup_dir.exists())

    def test_run_update_rolls_back_when_new_version_cannot_launch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)
            calls = []

            def fake_relaunch(directory, entry):
                calls.append((Path(directory), entry))
                if len(calls) == 1:
                    raise OSError("cannot launch")

            with mock.patch("lulu_pet.update_helper.relaunch_entry", side_effect=fake_relaunch):
                with self.assertRaises(UpdateError):
                    update_helper.run_update(install, staged)
            self.assertEqual(len(calls), 2)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")
            self.assertTrue((install / "old-only.txt").is_file())
            self.assertFalse(install.with_name(install.name + ".old").exists())

    def test_main_with_no_relaunch_applies_and_exits_zero(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)
            log = root / "update.log"
            code = update_helper.main(
                [
                    "--install-dir",
                    str(install),
                    "--staged-dir",
                    str(staged),
                    "--pid",
                    "0",
                    "--log",
                    str(log),
                    "--no-relaunch",
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "new")
            self.assertIn("更新完成", log.read_text(encoding="utf-8"))

    def test_main_returns_error_for_incomplete_staged_dir(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, _ = self._make_install(root)
            staged = root / "bad"
            staged.mkdir()
            with mock.patch.object(update_helper, "_show_error"):
                code = update_helper.main(
                    ["--install-dir", str(install), "--staged-dir", str(staged), "--pid", "0", "--no-relaunch"]
                )
            self.assertEqual(code, 1)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")

    def test_incomplete_copy_is_treated_as_failure_and_rolls_back(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, staged = self._make_install(root)

            def copy_nothing(*args, **kwargs):
                return None

            with mock.patch("lulu_pet.update_helper.shutil.copytree", side_effect=copy_nothing):
                with self.assertRaises(UpdateError):
                    update_helper.apply_staged_update(install, staged)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")
            self.assertTrue((install / "old-only.txt").is_file())
            self.assertFalse(install.with_name(install.name + ".old").exists())

    def test_restore_backup_falls_back_to_copy_when_rename_fails(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, _ = self._make_install(root)
            backup = install.with_name(install.name + ".old")
            install.rename(backup)
            install.mkdir()
            (install / "half.tmp").write_text("partial", encoding="utf-8")

            def fail_rename(source, target, *args, **kwargs):
                if Path(target) == install:
                    raise OSError("rename blocked")
                raise AssertionError("unexpected rename")

            with mock.patch.object(update_helper, "_rename_with_retry", side_effect=fail_rename):
                update_helper.rollback_update(install, backup)
            self.assertEqual((install / "LuluDesktopPet.exe").read_text(encoding="utf-8"), "old")
            self.assertTrue((install / "old-only.txt").is_file())
            self.assertFalse((install / "half.tmp").exists())

    def test_failure_hint_points_to_backup_when_original_is_empty(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, _ = self._make_install(root)
            backup = install.with_name(install.name + ".old")
            install.rename(backup)
            install.mkdir()
            hint = update_helper.format_failure_hint(install)
            self.assertIn("LuluDesktopPet.old", hint)
            self.assertIn("改名为 LuluDesktopPet", hint)

            shutil.rmtree(backup)
            self.assertEqual(update_helper.format_failure_hint(install), "")

    def test_cleanup_stale_backup_only_removes_after_healthy_install(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            install, _ = self._make_install(root)
            backup = install.with_name(install.name + ".old")
            backup.mkdir()
            (backup / "stale.txt").write_text("old", encoding="utf-8")

            self.assertTrue(update_helper.cleanup_stale_backup(install))
            self.assertFalse(backup.exists())

            backup.mkdir()
            (install / "LuluDesktopPet.exe").unlink()
            self.assertFalse(update_helper.cleanup_stale_backup(install))
            self.assertTrue(backup.exists())


if __name__ == "__main__":
    unittest.main()
