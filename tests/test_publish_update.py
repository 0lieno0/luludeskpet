import contextlib
import hashlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lulu_pet import update_config


ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("publish_update", ROOT / "scripts" / "publish_update.py")
publish_update = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(publish_update)


class PublishScriptTests(unittest.TestCase):
    def test_build_manifest_and_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "水豚噜噜-全形象版.zip"
            zip_path.write_bytes(b"fake-zip-content")
            manifest = publish_update.build_manifest("me/lulu-desktop-pet", "v1.04", zip_path, "  新增检查更新  ")

            self.assertEqual(manifest["version"], "1.04")
            self.assertEqual(manifest["sha256"], hashlib.sha256(b"fake-zip-content").hexdigest())
            self.assertEqual(manifest["size"], len(b"fake-zip-content"))
            self.assertEqual(manifest["notes"], "新增检查更新")
            self.assertEqual(
                manifest["url"],
                "https://github.com/me/lulu-desktop-pet/releases/download/v1.04/LuluDesktopPet-v1.04.zip",
            )
            self.assertEqual(
                publish_update.manifest_url_for("me/lulu-desktop-pet"),
                "https://github.com/me/lulu-desktop-pet/releases/latest/download/latest.json",
            )

    def test_build_manifest_rejects_bad_repo_or_missing_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "a.zip"
            zip_path.write_bytes(b"x")
            with self.assertRaises(ValueError):
                publish_update.build_manifest("bad-repo", "1.04", zip_path)
            with self.assertRaises(FileNotFoundError):
                publish_update.build_manifest("me/lulu", "1.04", Path(tmp) / "missing.zip")

    def test_cli_writes_latest_json_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "water-lulu.zip"
            zip_path.write_bytes(b"zip-data")
            out = Path(tmp) / "latest.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = publish_update.main(
                    [
                        "--repo",
                        "me/lulu",
                        "--version",
                        "1.04",
                        "--zip",
                        str(zip_path),
                        "--notes",
                        "修复若干问题",
                        "--manifest-out",
                        str(out),
                    ]
                )
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], "1.04")
            self.assertEqual(data["notes"], "修复若干问题")
            self.assertIn("LuluDesktopPet-v1.04.zip", data["url"])
            self.assertIn("releases/latest/download/latest.json", buffer.getvalue())

    def test_publish_requires_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "a.zip"
            zip_path.write_bytes(b"x")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}, clear=False), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = publish_update.main(
                    [
                        "--repo",
                        "me/lulu",
                        "--version",
                        "1.04",
                        "--zip",
                        str(zip_path),
                        "--manifest-out",
                        str(Path(tmp) / "latest.json"),
                        "--publish",
                    ]
                )
            self.assertEqual(code, 2)
            self.assertIn("GITHUB_TOKEN", err.getvalue())

    def test_update_config_reads_manifest_url_from_env(self):
        with mock.patch.dict(os.environ, {"LULU_UPDATE_MANIFEST_URL": "http://127.0.0.1:8000/latest.json"}):
            self.assertEqual(update_config.manifest_url(), "http://127.0.0.1:8000/latest.json")
            self.assertEqual(update_config.manifest_urls(), ["http://127.0.0.1:8000/latest.json"])
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LULU_UPDATE_MANIFEST_URL", None)
            self.assertIn("0lieno0/luludeskpet", update_config.manifest_url())
            urls = update_config.manifest_urls()
            self.assertEqual(urls[0], "https://github.com/0lieno0/luludeskpet/releases/latest/download/latest.json")
            self.assertGreaterEqual(len(urls), 2)
            for mirror in urls[1:]:
                self.assertTrue(mirror.endswith(urls[0]))

    def test_mirror_urls_only_expands_github_urls(self):
        self.assertEqual(update_config.mirror_urls(""), [])
        self.assertEqual(update_config.mirror_urls("https://example.com/a.zip"), ["https://example.com/a.zip"])
        urls = update_config.mirror_urls("https://github.com/me/repo/releases/download/v1.04/a.zip")
        self.assertEqual(urls[0], "https://github.com/me/repo/releases/download/v1.04/a.zip")
        self.assertEqual(len(urls), 1 + len(update_config.MIRROR_PREFIXES))


if __name__ == "__main__":
    unittest.main()
