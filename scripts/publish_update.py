#!/usr/bin/env python3
"""生成 latest.json，并可把更新包上传到 GitHub Releases。

用法（只生成清单）：
    python scripts/publish_update.py --repo OWNER/REPO --version 1.04 \
        --zip D:/path/LuluDesktopPet-v1.04.zip --notes "修复与改进" --manifest-out latest.json

发布到 GitHub（优先用环境变量 GITHUB_TOKEN；未设置时自动读取本机 Git 凭证管理器中已登录的 GitHub 凭据，
凭据具备 contents:write 权限即可）：
    python scripts/publish_update.py --repo OWNER/REPO --version 1.04 \
        --zip D:/path/LuluDesktopPet-v1.04.zip --notes "修复与改进" --publish
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


GITHUB_API = "https://api.github.com"
GITHUB_UPLOAD_API = "https://uploads.github.com"
USER_AGENT = "LuluDesktopPet-ReleasePublisher"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_url_for(repo: str) -> str:
    return f"https://github.com/{repo.strip('/')}/releases/latest/download/latest.json"


def build_manifest(repo: str, version: str, zip_path: Path, notes: str = "", asset_name: str | None = None) -> dict[str, Any]:
    repo = repo.strip().strip("/")
    if repo.count("/") != 1 or any(not part for part in repo.split("/")):
        raise ValueError("repo 必须是 OWNER/REPO 格式")
    version = version.strip().lstrip("v")
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        raise FileNotFoundError(f"找不到更新包：{zip_path}")
    asset_name = asset_name or f"LuluDesktopPet-v{version}.zip"
    if not asset_name.lower().endswith(".zip"):
        asset_name += ".zip"
    url = (
        f"https://github.com/{repo}/releases/download/v{version}/"
        f"{urllib.parse.quote(asset_name)}"
    )
    return {
        "version": version,
        "url": url,
        "sha256": sha256_of(zip_path),
        "size": zip_path.stat().st_size,
        "notes": notes.strip(),
    }


def _api_request(
    method: str,
    url: str,
    token: str,
    data: bytes | None = None,
    content_type: str | None = None,
    allow_not_found: bool = False,
    timeout: float = 120,
) -> tuple[int, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            if not raw:
                return response.status, None
            try:
                return response.status, json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return response.status, raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if allow_not_found and exc.code == 404:
            return 404, None
        raise RuntimeError(f"GitHub API {method} {url} 失败（HTTP {exc.code}）：{body[:500]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 GitHub：{exc}") from exc


def _current_commitish() -> str:
    """获取当前仓库 HEAD，供 GitHub 在 tag 不存在时基于正确提交创建 Release。"""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _ensure_release(repo: str, version: str, token: str, notes: str) -> dict[str, Any]:
    tag = f"v{version}"
    status, release = _api_request(
        "GET",
        f"{GITHUB_API}/repos/{repo}/releases/tags/{tag}",
        token,
        allow_not_found=True,
    )
    if status == 200 and isinstance(release, dict):
        # 已存在的同名发布：更新说明即可
        payload = json.dumps({"body": notes}).encode("utf-8")
        _, updated = _api_request(
            "PATCH",
            f"{GITHUB_API}/repos/{repo}/releases/{release['id']}",
            token,
            data=payload,
            content_type="application/json",
        )
        return updated if isinstance(updated, dict) else release
    create_payload: dict[str, Any] = {
        "tag_name": tag,
        "name": f"水豚噜噜 v{version}",
        "body": notes,
        "draft": False,
        "prerelease": False,
    }
    # 不传 target_commitish 时 GitHub 会在默认分支的旧提交上建 tag，
    # 导致 Release 的 created_at 过早、/releases/latest 仍指向上一个版本。
    commitish = _current_commitish()
    if commitish:
        create_payload["target_commitish"] = commitish
    _, created = _api_request(
        "POST",
        f"{GITHUB_API}/repos/{repo}/releases",
        token,
        data=json.dumps(create_payload).encode("utf-8"),
        content_type="application/json",
    )
    return created


def token_from_git_credential(host: str = "github.com") -> str:
    """从本机 Git 凭证管理器（如 Git Credential Manager）读取该主机已登录的凭据。"""
    try:
        completed = subprocess.run(
            ["git", "credential", "fill"],
            input=f"protocol=https\nhost={host}\n\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed.returncode != 0:
        return ""
    for line in completed.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    return ""


def resolve_github_token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    return token_from_git_credential()


def _upload_asset(release: dict[str, Any], repo: str, asset_name: str, data: bytes, content_type: str, token: str) -> None:
    for asset in release.get("assets", []) or []:
        if asset.get("name") == asset_name:
            _api_request(
                "DELETE",
                f"{GITHUB_API}/repos/{repo}/releases/assets/{asset['id']}",
                token,
            )
    url = (
        f"{GITHUB_UPLOAD_API}/repos/{repo}/releases/{release['id']}/assets"
        f"?name={urllib.parse.quote(asset_name)}"
    )
    _api_request("POST", url, token, data=data, content_type=content_type, timeout=600)


def publish_release(repo: str, version: str, zip_path: Path, notes: str, token: str) -> dict[str, Any]:
    repo = repo.strip().strip("/")
    version = version.strip().lstrip("v")
    zip_path = Path(zip_path)
    manifest = build_manifest(repo, version, zip_path, notes)
    asset_name = f"LuluDesktopPet-v{version}.zip"
    release = _ensure_release(repo, version, token, notes)
    _upload_asset(release, repo, asset_name, zip_path.read_bytes(), "application/zip", token)
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    _upload_asset(release, repo, "latest.json", manifest_bytes, "application/json", token)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成/上传水豚噜噜更新清单")
    parser.add_argument("--repo", required=True, help="GitHub 仓库，格式 OWNER/REPO")
    parser.add_argument("--version", required=True, help="版本号，例如 1.04")
    parser.add_argument("--zip", required=True, help="更新包 zip 路径")
    parser.add_argument("--notes", default="", help="更新说明")
    parser.add_argument("--notes-file", default=None, help="从文本文件读取更新说明")
    parser.add_argument("--asset-name", default=None, help="GitHub Release 里的 zip 文件名（默认 LuluDesktopPet-v版本.zip）")
    parser.add_argument("--manifest-out", default="latest.json", help="本地 latest.json 输出路径")
    parser.add_argument("--publish", action="store_true", help="上传到 GitHub Releases（需要 GITHUB_TOKEN 或本机 Git 凭证管理器已登录 GitHub）")
    args = parser.parse_args(argv)

    notes = args.notes
    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8").strip()
    manifest = build_manifest(args.repo, args.version, Path(args.zip), notes, args.asset_name)
    manifest_path = Path(args.manifest_out)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"latest.json 已生成：{manifest_path}")
    print(f"更新清单地址：{manifest_url_for(args.repo)}")
    print(f"更新包：{manifest['url']}（{manifest['size']} bytes，SHA256 {manifest['sha256']}）")

    if args.publish:
        token = resolve_github_token()
        if not token:
            print("未设置 GITHUB_TOKEN，且本机 Git 凭证管理器中没有 GitHub 登录凭据，无法发布到 GitHub Releases", file=sys.stderr)
            return 2
        publish_release(args.repo, args.version, Path(args.zip), notes, token)
        print(f"已发布到 GitHub Releases：https://github.com/{args.repo.strip('/')}/releases/tag/v{args.version.strip().lstrip('v')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
