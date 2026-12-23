from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from .updater import MAIN_EXE_NAME, UPDATER_EXE_NAME, UpdateError


def _log(log_path: str | Path | None, message: str) -> None:
    if not log_path:
        return
    try:
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}\n")
    except OSError:
        pass


def _show_error(message: str) -> None:
    if os.name == "nt" and os.environ.get("LULU_UPDATER_NO_DIALOG") != "1":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, "水豚噜噜更新", 0x10)
        except Exception:  # noqa: BLE001
            pass


def wait_for_process_exit(pid: int, timeout: float = 120.0) -> bool:
    """等待旧桌宠进程退出；pid<=0 或非 Windows 时直接返回。"""
    if pid <= 0 or os.name != "nt":
        return True
    synchronize = 0x00100000
    wait_object_0 = 0x00000000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(synchronize, False, int(pid))
    if not handle:
        return True
    try:
        result = kernel32.WaitForSingleObject(handle, int(timeout * 1000))
        return result == wait_object_0
    finally:
        kernel32.CloseHandle(handle)


def _rename_with_retry(source: Path, target: Path, attempts: int = 24, delay: float = 0.25) -> None:
    for attempt in range(attempts):
        try:
            source.rename(target)
            return
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def apply_staged_update(
    install_dir: Path,
    staged_dir: Path,
    entry_name: str = MAIN_EXE_NAME,
    log_path: str | Path | None = None,
) -> Path:
    """用 staged_dir 替换 install_dir；失败时恢复旧目录。返回旧目录备份路径。"""
    install_dir = Path(install_dir)
    staged_dir = Path(staged_dir)
    if not install_dir.is_dir():
        raise UpdateError(f"找不到安装目录：{install_dir}")
    if not staged_dir.is_dir() or not (staged_dir / entry_name).is_file():
        raise UpdateError("已下载的新版本不完整，缺少启动程序")

    backup_dir = install_dir.with_name(install_dir.name + ".old")
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)
    _log(log_path, f"替换开始：{install_dir} <- {staged_dir}")
    _rename_with_retry(install_dir, backup_dir)
    try:
        shutil.copytree(staged_dir, install_dir)
        if not (install_dir / entry_name).is_file():
            raise UpdateError("复制后的新版本缺少启动程序")
    except Exception:
        _log(log_path, "复制新版本失败，开始回滚\n" + traceback.format_exc())
        shutil.rmtree(install_dir, ignore_errors=True)
        if backup_dir.exists():
            _rename_with_retry(backup_dir, install_dir)
        raise
    _log(log_path, f"已替换为新版本，旧版本备份在 {backup_dir}")
    return backup_dir


def rollback_update(install_dir: Path, backup_dir: Path) -> None:
    install_dir = Path(install_dir)
    backup_dir = Path(backup_dir)
    shutil.rmtree(install_dir, ignore_errors=True)
    if backup_dir.exists():
        _rename_with_retry(backup_dir, install_dir)


def relaunch_entry(install_dir: Path, entry_name: str = MAIN_EXE_NAME) -> subprocess.Popen:
    exe_path = Path(install_dir) / entry_name
    if not exe_path.is_file():
        raise FileNotFoundError(str(exe_path))
    creationflags = 0
    if os.name == "nt":
        creationflags = 0x00000008 | 0x00000200
    return subprocess.Popen(  # noqa: S603 - 固定可执行路径
        [str(exe_path)],
        cwd=str(install_dir),
        close_fds=True,
        creationflags=creationflags,
    )


def _cleanup_safely(cleanup_dir: Path | None, install_dir: Path) -> None:
    if cleanup_dir is None:
        return
    try:
        cleanup = Path(cleanup_dir).resolve()
        install = Path(install_dir).resolve()
    except OSError:
        return
    if cleanup == install or cleanup in install.parents:
        return
    if cleanup.exists():
        shutil.rmtree(cleanup, ignore_errors=True)


def run_update(
    install_dir: Path,
    staged_dir: Path,
    entry_name: str = MAIN_EXE_NAME,
    log_path: str | Path | None = None,
    cleanup_dir: Path | None = None,
    relaunch: bool = True,
) -> bool:
    try:
        backup_dir = apply_staged_update(install_dir, staged_dir, entry_name, log_path)
    except Exception as exc:
        _log(log_path, f"替换失败：{exc}")
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"替换新版本失败，已保留旧版本：{exc}") from exc

    if relaunch:
        try:
            relaunch_entry(install_dir, entry_name)
        except Exception as exc:  # noqa: BLE001
            _log(log_path, f"启动新版本失败：{exc}\n{traceback.format_exc()}")
            rollback_update(install_dir, backup_dir)
            try:
                relaunch_entry(install_dir, entry_name)
            except Exception:  # noqa: BLE001
                pass
            raise UpdateError(f"启动新版本失败，已回滚旧版本：{exc}") from exc

    shutil.rmtree(backup_dir, ignore_errors=True)
    _cleanup_safely(cleanup_dir, install_dir)
    _log(log_path, "更新完成")
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=UPDATER_EXE_NAME, add_help=False)
    parser.add_argument("--install-dir", required=True)
    parser.add_argument("--staged-dir", required=True)
    parser.add_argument("--entry", default=MAIN_EXE_NAME)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--log", default=None)
    parser.add_argument("--cleanup-dir", default=None)
    parser.add_argument("--no-relaunch", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _log(args.log, f"更新助手启动，等待进程 {args.pid} 退出")
    if not wait_for_process_exit(args.pid):
        _log(args.log, "等待旧进程退出超时")
        _show_error("等待桌宠退出超时，更新未执行。请手动退出桌宠后重试。")
        return 2
    time.sleep(0.2)
    try:
        run_update(
            Path(args.install_dir),
            Path(args.staged_dir),
            entry_name=args.entry,
            log_path=args.log,
            cleanup_dir=Path(args.cleanup_dir) if args.cleanup_dir else None,
            relaunch=not args.no_relaunch,
        )
    except Exception as exc:  # noqa: BLE001
        _log(args.log, f"更新失败：{exc}\n{traceback.format_exc()}")
        _show_error(str(exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
