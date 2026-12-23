from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__


CHUNK_SIZE = 256 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
MAIN_EXE_NAME = "LuluDesktopPet.exe"
UPDATER_EXE_NAME = "LuluUpdater.exe"
INTERNAL_DIR_NAME = "_internal"
USER_AGENT = f"LuluDesktopPet/{__version__}"


class UpdateError(Exception):
    """用户可读的更新失败原因。"""


class UpdateCancelled(UpdateError):
    """用户主动取消下载。"""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    sha256: str
    size: int = 0
    notes: str = ""


def parse_version(value: str) -> tuple[int, ...]:
    text = str(value).strip().lower()
    if text.startswith("v"):
        text = text[1:]
    core = text.split("-", 1)[0].split("+", 1)[0]
    parts = core.split(".")
    if not parts or len(parts) > 4 or any(not part.isdigit() for part in parts):
        raise UpdateError(f"无效版本号：{value!r}")
    return tuple(int(part) for part in parts)


def is_newer_version(latest: str, current: str) -> bool:
    left = parse_version(latest)
    right = parse_version(current)
    length = max(len(left), len(right))
    return left + (0,) * (length - len(left)) > right + (0,) * (length - len(right))


def parse_manifest(payload: bytes | str | dict[str, Any]) -> UpdateInfo:
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = bytes(payload).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UpdateError("更新清单不是有效的 UTF-8 文本") from exc
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise UpdateError("更新清单格式不正确") from exc
    else:
        data = payload
    if not isinstance(data, dict):
        raise UpdateError("更新清单格式不正确")

    version = data.get("version")
    url = data.get("url")
    sha256 = data.get("sha256")
    size = data.get("size", 0)
    notes = data.get("notes", "")

    if not isinstance(version, str) or not version.strip():
        raise UpdateError("更新清单缺少版本号")
    version = version.strip()
    parse_version(version)

    if not isinstance(url, str) or not url.strip():
        raise UpdateError("更新清单缺少下载地址")
    url = url.strip()
    if urllib.parse.urlparse(url).scheme.lower() not in ("http", "https"):
        raise UpdateError("更新下载地址必须以 http/https 开头")

    if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256.strip()):
        raise UpdateError("更新清单缺少有效的 SHA256 校验值")
    sha256 = sha256.strip().lower()

    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise UpdateError("更新清单的文件大小无效")
    if not isinstance(notes, str):
        notes = ""

    return UpdateInfo(version=version, url=url, sha256=sha256, size=size, notes=notes.strip())


def fetch_manifest(url: str, timeout: float = 12.0) -> UpdateInfo:
    url = (url or "").strip()
    if not url or "OWNER/REPO" in url:
        raise UpdateError("尚未配置更新地址，请先在 update_config.py 中填写 GitHub 仓库地址")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_MANIFEST_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("找不到更新清单（404），可能还没有发布新版本") from exc
        raise UpdateError(f"检查更新失败（服务器返回 {exc.code}）") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateError(f"检查更新失败，请检查网络后重试：{reason}") from exc
    if len(raw) > MAX_MANIFEST_BYTES:
        raise UpdateError("更新清单过大，已拒绝")
    return parse_manifest(raw)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _matches_info(path: Path, info: UpdateInfo) -> bool:
    try:
        if not path.is_file():
            return False
        if info.size and path.stat().st_size != info.size:
            return False
        return _file_sha256(path).lower() == info.sha256.lower()
    except OSError:
        return False


def _download_file_name(info: UpdateInfo) -> str:
    name = Path(urllib.parse.urlparse(info.url).path).name
    if not name or not name.lower().endswith(".zip"):
        name = f"LuluDesktopPet-{info.version}.zip"
    return name


def download_update(
    info: UpdateInfo,
    target_dir: Path,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Any | None = None,
    timeout: float = 60.0,
) -> Path:
    """下载更新包到 target_dir，校验 SHA256 后返回 zip 路径。"""
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    final_path = target_dir / _download_file_name(info)
    if _matches_info(final_path, info):
        if progress:
            size = final_path.stat().st_size
            progress(size, size)
        return final_path

    part_path = target_dir / (final_path.name + ".part")
    if part_path.exists():
        try:
            part_path.unlink()
        except OSError:
            pass

    request = urllib.request.Request(info.url, headers={"User-Agent": USER_AGENT})
    hasher = hashlib.sha256()
    downloaded = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, part_path.open("wb") as handle:
            header_length = response.headers.get("Content-Length") if getattr(response, "headers", None) else None
            try:
                total = int(header_length) if header_length else info.size
            except (TypeError, ValueError):
                total = info.size
            if progress:
                progress(0, total)
            while True:
                if cancelled is not None and cancelled.is_set():
                    raise UpdateCancelled("已取消更新")
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                handle.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if progress:
                    progress(downloaded, total)
    except UpdateCancelled:
        part_path.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - 统一转成用户可读错误
        part_path.unlink(missing_ok=True)
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"下载更新包失败：{exc}") from exc

    if downloaded != info.size and info.size > 0:
        part_path.unlink(missing_ok=True)
        raise UpdateError("更新包大小不一致，请重试")
    if hasher.hexdigest().lower() != info.sha256.lower():
        part_path.unlink(missing_ok=True)
        raise UpdateError("更新包校验失败（SHA256 不一致），请重试")
    part_path.replace(final_path)
    return final_path


def _safe_member_path(root: Path, member_name: str) -> Path | None:
    normalized = member_name.replace("\\", "/")
    if not normalized or normalized.startswith("/"):
        raise UpdateError("更新包包含非法路径")
    parts = [part for part in normalized.split("/") if part]
    if not parts:
        return None
    if any(part in (".", "..") for part in parts):
        raise UpdateError("更新包包含非法路径")
    if parts[0].endswith(":"):
        raise UpdateError("更新包包含非法路径")
    target = (root / Path(*parts)).resolve()
    if target != root and root not in target.parents:
        raise UpdateError("更新包包含非法路径")
    return target


def _locate_staged_root(extract_root: Path) -> Path:
    candidates = (extract_root / "LuluDesktopPet", extract_root)
    for candidate in candidates:
        if (
            (candidate / MAIN_EXE_NAME).is_file()
            and (candidate / UPDATER_EXE_NAME).is_file()
            and (candidate / INTERNAL_DIR_NAME).is_dir()
        ):
            return candidate
    raise UpdateError("更新包结构不正确：缺少 LuluDesktopPet.exe、LuluUpdater.exe 或 _internal")


def extract_update(zip_path: Path, extract_dir: Path) -> Path:
    """安全解压更新包，返回可替换的新版本目录（含 exe 与 _internal）。"""
    zip_path = Path(zip_path)
    extract_root = Path(extract_dir).resolve()
    if extract_root.exists():
        shutil.rmtree(extract_root)
    extract_root.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    try:
        with zipfile.ZipFile(zip_path) as archive:
            infos = archive.infolist()
            if len(infos) > 10000:
                raise UpdateError("更新包文件数量异常")
            for info in infos:
                target = _safe_member_path(extract_root, info.filename)
                if target is None:
                    continue
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                total_bytes += info.file_size
                if total_bytes > MAX_UNCOMPRESSED_BYTES:
                    raise UpdateError("更新包解压后体积异常")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open("wb") as destination:
                    shutil.copyfileobj(source, destination, CHUNK_SIZE)
    except UpdateError:
        shutil.rmtree(extract_root, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        shutil.rmtree(extract_root, ignore_errors=True)
        raise UpdateError(f"解压更新包失败：{exc}") from exc
    return _locate_staged_root(extract_root)


def stage_update(
    info: UpdateInfo,
    updates_root: Path,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Any | None = None,
) -> tuple[Path, Path]:
    """下载 + 校验 + 解压，返回 (可替换的新版本目录, 本次版本缓存目录)。"""
    version_dir = Path(updates_root) / f"v{info.version}"
    zip_path = download_update(info, version_dir, progress=progress, cancelled=cancelled)
    staged_dir = extract_update(zip_path, version_dir / "extracted")
    return staged_dir, version_dir


def launch_updater(
    helper_source: Path,
    install_dir: Path,
    staged_dir: Path,
    updates_root: Path,
    parent_pid: int,
    cleanup_dir: Path | None = None,
) -> Path:
    """把更新助手复制到缓存目录后启动，避免占用待替换的安装目录。"""
    helper_source = Path(helper_source)
    if not helper_source.is_file():
        raise UpdateError("缺少更新助手 LuluUpdater.exe，无法自动安装更新")
    updates_root = Path(updates_root)
    runner_dir = updates_root / "runner"
    runner_dir.mkdir(parents=True, exist_ok=True)
    runner = runner_dir / UPDATER_EXE_NAME
    if helper_source.resolve() != runner.resolve():
        shutil.copy2(helper_source, runner)
    log_path = updates_root / "update.log"
    args: list[str] = [
        str(runner),
        "--install-dir",
        str(install_dir),
        "--staged-dir",
        str(staged_dir),
        "--pid",
        str(int(parent_pid)),
        "--log",
        str(log_path),
    ]
    if cleanup_dir is not None:
        args.extend(["--cleanup-dir", str(cleanup_dir)])
    creationflags = 0
    if os.name == "nt":
        creationflags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(  # noqa: S603 - 固定参数，不经过 shell
        args,
        cwd=str(runner_dir),
        close_fds=True,
        creationflags=creationflags,
    )
    return log_path
