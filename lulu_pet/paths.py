from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "LuluDesktopPet"


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", project_root()))
    return base.joinpath(*parts)


def user_data_dir() -> Path:
    """Writable user data folder that survives replacing the release folder."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
    return project_root() / "config"


def user_settings_path() -> Path:
    return user_data_dir() / "settings.json"


def legacy_settings_path() -> Path:
    return resource_path("config", "settings.json")


def user_cache_dir() -> Path:
    """Cache/update workspace under LOCALAPPDATA for frozen builds."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
    return project_root() / ".lulu_updates"


def updates_dir() -> Path:
    return user_cache_dir() / "updates"


def user_lan_store_path() -> Path:
    """LAN identity file sits next to settings so upgrades keep the same peer id."""
    return user_data_dir() / "lan.json"


def user_care_state_path() -> Path:
    """养成玩法状态（饱食/清洁/心情/精力/亲密度），与设置同目录。"""
    return user_data_dir() / "care_state.json"


def user_characters_dir() -> Path:
    """用户自行添加的自定义形象目录，放在桌宠目录内的 config 下（不占 C 盘用户目录），升级覆盖时保留。"""
    return resource_path("config", "characters")


def user_favorites_path() -> Path:
    """收藏（置顶）的形象列表，与自定义形象一起放在桌宠目录 config 下。"""
    return resource_path("config") / "character_favorites.json"


def legacy_user_characters_dir() -> Path:
    """旧版本把自定义形象放在用户数据目录（%APPDATA%），仅用于把旧数据迁到桌宠目录。"""
    return user_data_dir() / "characters"


def legacy_user_favorites_path() -> Path:
    """旧版本收藏文件放在用户数据目录，仅用于把旧数据迁到桌宠目录。"""
    return user_data_dir() / "character_favorites.json"
