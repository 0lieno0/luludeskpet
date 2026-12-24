import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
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
            with (
                mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}, clear=False),
                mock.patch.object(publish_update, "token_from_git_credential", return_value=""),
                contextlib.redirect_stderr(err),
                contextlib.redirect_stdout(io.StringIO()),
            ):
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

    def test_token_from_git_credential_reads_password_line(self):
        completed = subprocess.CompletedProcess(
            ["git", "credential", "fill"],
            0,
            stdout="protocol=https\nhost=github.com\nusername=me\npassword=abc123\n",
            stderr="",
        )
        with mock.patch.object(publish_update.subprocess, "run", return_value=completed) as run:
            self.assertEqual(publish_update.token_from_git_credential(), "abc123")
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["git", "credential", "fill"])
        self.assertIn("host=github.com", kwargs["input"])
        self.assertEqual(kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")

    def test_token_from_git_credential_handles_failure_and_timeout(self):
        failed = subprocess.CompletedProcess(["git", "credential", "fill"], 1, stdout="", stderr="fatal")
        with mock.patch.object(publish_update.subprocess, "run", return_value=failed):
            self.assertEqual(publish_update.token_from_git_credential(), "")
        with mock.patch.object(publish_update.subprocess, "run", side_effect=OSError("no git")):
            self.assertEqual(publish_update.token_from_git_credential(), "")
        with mock.patch.object(publish_update.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 20)):
            self.assertEqual(publish_update.token_from_git_credential(), "")

    def test_resolve_github_token_prefers_env_then_git_credential(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "env-token"}, clear=False):
            with mock.patch.object(publish_update, "token_from_git_credential") as from_git:
                self.assertEqual(publish_update.resolve_github_token(), "env-token")
                from_git.assert_not_called()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}, clear=False):
            with mock.patch.object(publish_update, "token_from_git_credential", return_value="git-token"):
                self.assertEqual(publish_update.resolve_github_token(), "git-token")

    def test_ensure_release_creates_release_when_tag_has_no_release_yet(self):
        created = {"id": 42, "assets": []}
        with mock.patch.object(
            publish_update,
            "_api_request",
            side_effect=[(404, None), (201, created)],
        ) as api:
            release = publish_update._ensure_release("me/lulu", "1.04", "tok", "说明")
        self.assertEqual(release, created)
        self.assertEqual(api.call_count, 2)
        first, second = api.call_args_list
        self.assertEqual(first.args[0], "GET")
        self.assertIn("/releases/tags/v1.04", first.args[1])
        self.assertTrue(first.kwargs.get("allow_not_found"))
        self.assertEqual(second.args[0], "POST")
        self.assertIn("/releases", second.args[1])
        payload = json.loads(second.kwargs["data"].decode("utf-8"))
        self.assertEqual(payload["tag_name"], "v1.04")

    def test_api_request_returns_404_only_when_allowed(self):
        error = urllib.error.HTTPError(
            "https://api.github.com/x", 404, "Not Found", {}, io.BytesIO(b'{"message":"Not Found"}')
        )
        with mock.patch.object(publish_update.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(publish_update._api_request("GET", "https://api.github.com/x", "t", allow_not_found=True), (404, None))
        with mock.patch.object(publish_update.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as ctx:
                publish_update._api_request("GET", "https://api.github.com/x", "t")
            self.assertIn("HTTP 404", str(ctx.exception))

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
        pref = update_config.mirror_urls("https://github.com/me/repo/releases/download/v1.04/a.zip", prefer_mirrors=True)
        self.assertEqual(pref[-1], urls[0])
        self.assertEqual(pref[:-1], urls[1:])
        self.assertEqual(
            update_config.mirror_urls("https://example.com/a.zip", prefer_mirrors=True),
            ["https://example.com/a.zip"],
        )


if __name__ == "__main__":
    unittest.main()
