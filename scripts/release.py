#!/usr/bin/env python3
"""一条命令完成发版：版本号 → 测试 → 打包主程序与更新助手 → 整理分发包 → zip → latest.json →（可选）上传 GitHub Releases。

用法：
    python scripts/release.py --version 1.26 --notes-file D:/lulu/_preview/release_notes_v1.26.txt --publish

只在本机打包、不上传（不发 --publish）：
    python scripts/release.py --version 1.26

说明：
- `--version` 与三处版本号（VERSION / lulu_pet/__init__.py / pyproject.toml）不一致时，会先把它们统一改成该版本号；
  不传 `--version` 时沿用 VERSION 里的当前版本。
- 更新说明依次取 `--notes`、`--notes-file`、`../_preview/release_notes_v<版本>.txt`（存在时）。
- 分发包会清掉本机个人数据（设置、局域网身份、游戏纪录、收藏、自定义形象），不带进 zip。
- 发布到 GitHub 优先用环境变量 `GITHUB_TOKEN`，否则读取本机 Git 凭证管理器里已登录的 GitHub 凭据。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import publish_update  # noqa: E402

DEFAULT_REPO = "0lieno0/luludeskpet"
FRIEND_ZIP_NAME = "水豚噜噜-全形象版.zip"
APP_DIR_NAME = "LuluDesktopPet"
VERSION_PATTERN = re.compile(r"^\d+(\.\d+)+$")

# 分发包的 _internal/config/ 里不应出现的本机个人文件（文件名通配）。
_PERSONAL_CONFIG_PATTERNS = (
    "*_records.json",
    "lan.json",
    "lan.json.tmp",
    "character_favorites.json",
    "character_favorites.json.tmp",
    "settings.json",
    "settings.json.tmp",
    "settings.example.json",
    "care_state.json",
    "care_state.json.tmp",
)
_PERSONAL_CONFIG_DIRS = ("characters",)


def normalize_version(raw: str) -> str:
    version = str(raw).strip().lstrip("vV")
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"版本号格式不正确：{raw!r}（应类似 1.26 或 1.26.1）")
    return version


def read_versions(root: Path) -> dict[str, str]:
    root = Path(root)
    version_file = (root / "VERSION").read_text(encoding="utf-8").strip()
    init_text = (root / "lulu_pet" / "__init__.py").read_text(encoding="utf-8")
    init_match = re.search(r'^__version__\s*=\s*"([^"]+)"', init_text, flags=re.MULTILINE)
    pyproject_text = (root / "pyproject.toml").read_text(encoding="utf-8")
    pyproject_match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, flags=re.MULTILINE)
    return {
        "VERSION": version_file,
        "lulu_pet/__init__.py": init_match.group(1) if init_match else "",
        "pyproject.toml": pyproject_match.group(1) if pyproject_match else "",
    }


def _write_lf(path: Path, text: str) -> None:
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def write_version(root: Path, version: str) -> None:
    """把三处版本号统一写成 version（保持 LF 换行）。"""
    root = Path(root)
    _write_lf(root / "VERSION", f"{version}\n")

    init_path = root / "lulu_pet" / "__init__.py"
    init_text = init_path.read_text(encoding="utf-8")
    init_new, count = re.subn(r'^(__version__\s*=\s*")[^"]*(")', rf"\g<1>{version}\g<2>", init_text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise RuntimeError(f"{init_path} 中找不到 __version__")
    _write_lf(init_path, init_new)

    pyproject_path = root / "pyproject.toml"
    pyproject_text = pyproject_path.read_text(encoding="utf-8")
    pyproject_new, count = re.subn(r'^(version\s*=\s*")[^"]*(")', rf"\g<1>{version}\g<2>", pyproject_text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise RuntimeError(f"{pyproject_path} 中找不到 version")
    _write_lf(pyproject_path, pyproject_new)


def run_tests(root: Path) -> None:
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    print("[测试] 离屏运行 unittest discover -s tests ...", flush=True)
    completed = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=str(root), env=env)
    if completed.returncode != 0:
        raise RuntimeError("单元测试未通过，已中止发版")


def build_dir_names(version: str) -> tuple[str, str]:
    """沿用历史约定：目录名不带点，例如 v1.25 → dist_v125 / build_v125。"""
    compact = version.replace(".", "")
    return f"dist_v{compact}", f"build_v{compact}"


def build_main(root: Path, version: str) -> Path:
    dist_name, build_name = build_dir_names(version)
    dist_dir = root / dist_name
    print(f"[打包] 主程序 → {dist_dir.name}", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "lulu-pet.spec",
            "--noconfirm",
            "--distpath",
            str(dist_dir),
            "--workpath",
            str(root / build_name),
        ],
        cwd=str(root),
        check=True,
    )
    app_dir = dist_dir / APP_DIR_NAME
    if not (app_dir / "LuluDesktopPet.exe").is_file():
        raise RuntimeError(f"打包后找不到 {app_dir / 'LuluDesktopPet.exe'}")
    return app_dir


def build_updater(root: Path) -> Path:
    print("[打包] 更新助手 LuluUpdater.exe", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "lulu-updater.spec",
            "--noconfirm",
            "--distpath",
            str(root / "dist_updater"),
            "--workpath",
            str(root / "build_updater"),
        ],
        cwd=str(root),
        check=True,
    )
    exe = root / "dist_updater" / "LuluUpdater.exe"
    if not exe.is_file():
        raise RuntimeError(f"打包后找不到 {exe}")
    return exe


def sanitize_config(config_dir: Path) -> None:
    """清掉会被带进分发包的本机个人数据：设置、局域网身份、游戏纪录、收藏与自定义形象。"""
    config_dir = Path(config_dir)
    if not config_dir.is_dir():
        return
    for pattern in _PERSONAL_CONFIG_PATTERNS:
        for path in config_dir.glob(pattern):
            if path.is_file():
                path.unlink()
    for name in _PERSONAL_CONFIG_DIRS:
        directory = config_dir / name
        if directory.exists():
            shutil.rmtree(directory)


def stage_release(app_dir: Path, updater_exe: Path, release_dir: Path, version: str) -> Path:
    stage_dir = release_dir / f"_stage{version}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    staged_app = stage_dir / APP_DIR_NAME
    staged_app.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(app_dir, staged_app)
    shutil.copy2(updater_exe, staged_app / "LuluUpdater.exe")
    sanitize_config(staged_app / "_internal" / "config")
    return staged_app


def zip_release(staged_app: Path, zip_path: Path) -> Path:
    zip_path = Path(zip_path)
    if zip_path.exists():
        zip_path.unlink()
    files = sorted(path for path in staged_app.rglob("*") if path.is_file())
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, Path(staged_app.name) / path.relative_to(staged_app))
    return zip_path


def resolve_notes(args: argparse.Namespace, root: Path, version: str) -> str:
    if args.notes is not None:
        return args.notes.strip()
    if args.notes_file:
        return Path(args.notes_file).read_text(encoding="utf-8").strip()
    default_file = root.parent / "_preview" / f"release_notes_v{version}.txt"
    if default_file.is_file():
        return default_file.read_text(encoding="utf-8").strip()
    return ""


def write_manifest(release_dir: Path, repo: str, version: str, zip_path: Path, notes: str) -> dict[str, Any]:
    manifest = publish_update.build_manifest(repo, version, zip_path, notes)
    manifest_path = release_dir / "latest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def create_git_tag(root: Path, version: str) -> None:
    tag = f"v{version}"
    existing = subprocess.run(["git", "tag", "--list", tag], cwd=str(root), capture_output=True, text=True, check=False)
    if existing.stdout.strip():
        print(f"[标签] {tag} 已存在，跳过", flush=True)
        return
    subprocess.run(["git", "tag", tag], cwd=str(root), check=True)
    print(f"[标签] 已创建本地标签 {tag}", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="水豚噜噜一键发版脚本")
    parser.add_argument("--version", default=None, help="目标版本号，例如 1.26；与当前版本不一致时会自动写入三处版本文件")
    parser.add_argument("--notes", default=None, help="更新说明文本")
    parser.add_argument("--notes-file", default=None, help="从文本文件读取更新说明")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub 仓库（默认 {DEFAULT_REPO}）")
    parser.add_argument("--release-dir", default=None, help="发布产物目录（默认项目同级的 north-cell-release）")
    parser.add_argument("--skip-tests", action="store_true", help="跳过单元测试")
    parser.add_argument("--skip-build", action="store_true", help="跳过 PyInstaller，复用已有的 dist_v版本 与 dist_updater")
    parser.add_argument("--publish", action="store_true", help="上传 zip 与 latest.json 到 GitHub Releases")
    parser.add_argument("--no-friend-zip", action="store_true", help="不额外复制一份「水豚噜噜-全形象版.zip」")
    parser.add_argument("--tag", action="store_true", help="在本机 git 仓库创建 v版本 标签")
    return parser


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(root) if root is not None else PROJECT_ROOT
    release_dir = Path(args.release_dir) if args.release_dir else root.parent / "north-cell-release"
    release_dir.mkdir(parents=True, exist_ok=True)

    # 1. 版本号
    if args.version is None:
        version = normalize_version(read_versions(root)["VERSION"])
    else:
        version = normalize_version(args.version)
        current = read_versions(root)
        if set(current.values()) != {version}:
            write_version(root, version)
            print(f"[版本] 三处版本号已统一为 {version}（原为 {current}），记得随本次改动一起提交", flush=True)
    remaining = {name: value for name, value in read_versions(root).items() if value != version}
    if remaining:
        raise RuntimeError(f"版本号不一致：{remaining}，期望 {version}")
    print(f"[版本] v{version}", flush=True)

    # 2. 测试
    if not args.skip_tests:
        run_tests(root)
    else:
        print("[测试] 已跳过", flush=True)

    # 3. 打包
    if args.skip_build:
        print("[打包] 已跳过，复用已有产物", flush=True)
    else:
        build_main(root, version)
        build_updater(root)
    dist_name, _ = build_dir_names(version)
    dist_app = root / dist_name / APP_DIR_NAME
    updater_exe = root / "dist_updater" / "LuluUpdater.exe"
    for required in (dist_app / "LuluDesktopPet.exe", updater_exe):
        if not required.is_file():
            raise RuntimeError(f"缺少打包产物：{required}")

    # 4. 整理分发包 + zip
    staged_app = stage_release(dist_app, updater_exe, release_dir, version)
    file_count = sum(1 for path in staged_app.rglob("*") if path.is_file())
    print(f"[整理] {staged_app}（{file_count} 个文件）", flush=True)
    zip_path = release_dir / f"LuluDesktopPet-v{version}.zip"
    zip_release(staged_app, zip_path)
    print(f"[压缩] {zip_path}（{zip_path.stat().st_size} bytes）", flush=True)
    if not args.no_friend_zip:
        shutil.copy2(zip_path, release_dir / FRIEND_ZIP_NAME)
        print(f"[压缩] 另存一份 {FRIEND_ZIP_NAME}", flush=True)

    # 5. latest.json
    notes = resolve_notes(args, root, version)
    manifest = write_manifest(release_dir, args.repo, version, zip_path, notes)
    print(f"[清单] {release_dir / 'latest.json'}（SHA256 {manifest['sha256']}）", flush=True)

    # 6. 可选：本地 tag / 上传 GitHub Releases
    if args.tag:
        create_git_tag(root, version)
    if args.publish:
        token = publish_update.resolve_github_token()
        if not token:
            print("未设置 GITHUB_TOKEN，且本机 Git 凭证管理器中没有 GitHub 登录凭据，无法发布", file=sys.stderr)
            return 2
        publish_update.publish_release(args.repo, version, zip_path, notes, token)
        print(f"[发布] 已上传 GitHub Releases：https://github.com/{args.repo.strip('/')}/releases/tag/v{version}", flush=True)
    else:
        print("[发布] 未加 --publish，仅在本机生成产物", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())