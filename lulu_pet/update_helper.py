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


def _remove_tree(path: Path, attempts: int = 4, delay: float = 0.3) -> None:
    """尽量删除目录；Windows 上文件句柄可能延迟释放，多试几次。"""
    path = Path(path)
    for attempt in range(attempts):
        if not path.exists():
            return
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        if attempt != attempts - 1:
            time.sleep(delay)


def _count_files(root: Path) -> int:
    return sum(1 for item in Path(root).rglob("*") if item.is_file())


def backup_dir_for(install_dir: Path) -> Path:
    install_dir = Path(install_dir)
    return install_dir.with_name(install_dir.name + ".old")


def format_failure_hint(install_dir: Path) -> str:
    """更新失败时给用户的补充说明，重点提示原目录为空时如何找回旧版本。"""
    install_dir = Path(install_dir)
    backup_dir = backup_dir_for(install_dir)
    lines: list[str] = []
    if backup_dir.is_dir():
        lines.append(
            f"旧版本备份仍在：{backup_dir}\n"
            f"如果原目录 {install_dir} 是空的，把这个备份文件夹改名为 {install_dir.name} 即可恢复。"
        )
    return "\n\n".join(lines)


def cleanup_stale_backup(install_dir: Path) -> bool:
    """启动时清理上次更新成功后残留的旧版本备份。只删同级的 .old 备份。"""
    install_dir = Path(install_dir)
    backup_dir = backup_dir_for(install_dir)
    if not backup_dir.is_dir():
        return False
    if not (install_dir / MAIN_EXE_NAME).is_file():
        return False
    _remove_tree(backup_dir)
    return not backup_dir.exists()


def _restore_backup(install_dir: Path, backup_dir: Path) -> None:
    """把旧版本备份恢复到 install_dir；优先整体改名，改名失败时改为复制兜底。"""
    install_dir = Path(install_dir)
    backup_dir = Path(backup_dir)
    if not backup_dir.exists():
        return
    shutil.rmtree(install_dir, ignore_errors=True)
    if not install_dir.exists():
        try:
            _rename_with_retry(backup_dir, install_dir, attempts=8, delay=0.25)
            return
        except OSError:
            pass
    install_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backup_dir, install_dir, dirs_exist_ok=True)


def apply_staged_update(
    install_dir: Path,
    staged_dir: Path,
    entry_name: str = MAIN_EXE_NAME,
    log_path: str | Path | None = None,
) -> Path:
    """用 staged_dir 覆盖 install_dir（原位置替换）；失败时恢复旧目录。返回旧目录备份路径。"""
    install_dir = Path(install_dir)
    staged_dir = Path(staged_dir)
    if not install_dir.is_dir():
        raise UpdateError(f"找不到安装目录：{install_dir}")
    if not staged_dir.is_dir() or not (staged_dir / entry_name).is_file():
        raise UpdateError("已下载的新版本不完整，缺少启动程序")

    backup_dir = backup_dir_for(install_dir)
    if backup_dir.exists():
        _remove_tree(backup_dir)
    expected_files = _count_files(staged_dir)
    _log(log_path, f"替换开始：{install_dir} <- {staged_dir}（{expected_files} 个文件）")
    _rename_with_retry(install_dir, backup_dir)
    try:
        shutil.copytree(staged_dir, install_dir)
        if not (install_dir / entry_name).is_file():
            raise UpdateError("复制后的新版本缺少启动程序")
        copied_files = _count_files(install_dir)
        if copied_files < expected_files:
            raise UpdateError(f"复制后的新版本文件不完整（{copied_files}/{expected_files}）")
    except Exception:
        _log(log_path, "复制新版本失败，开始回滚\n" + traceback.format_exc())
        _restore_backup(install_dir, backup_dir)
        raise
    _log(log_path, f"已替换原位置 {install_dir}，旧版本备份在 {backup_dir}")
    return backup_dir


def rollback_update(install_dir: Path, backup_dir: Path) -> None:
    _restore_backup(install_dir, backup_dir)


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
        _remove_tree(cleanup)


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

    _remove_tree(backup_dir)
    _cleanup_safely(cleanup_dir, install_dir)
    _log(log_path, f"更新完成：新版本已安装到原位置 {install_dir}")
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
        hint = format_failure_hint(args.install_dir)
        _show_error(f"{exc}\n\n{hint}" if hint else str(exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
