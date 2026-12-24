from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


CHARACTER_SCALE_MIN_PERCENT = 50
CHARACTER_SCALE_MAX_PERCENT = 500
DEFAULT_CHARACTER_SCALE_PERCENT = 100
# 喜欢的形象自动轮播：默认关闭，间隔 3–3600 秒（默认 10 秒）。
FAVORITE_ROTATE_MIN_SECONDS = 3
FAVORITE_ROTATE_MAX_SECONDS = 3600
DEFAULT_FAVORITE_ROTATE_SECONDS = 10
# 内置形象与用户自定义形象允许的图片格式。
CHARACTER_FILE_EXTENSIONS = (".gif", ".png", ".jpg", ".jpeg", ".webp")


def is_supported_character_file(value: object) -> bool:
    """合法形象文件名：只能是文件名本身（不含路径）且为受支持的图片扩展名。"""
    if not isinstance(value, str):
        return False
    name = value.strip()
    if not name or len(name) > 120 or "/" in name or "\\" in name or ".." in name:
        return False
    if Path(name).name != name:
        return False
    return name.lower().endswith(CHARACTER_FILE_EXTENSIONS)


def clamp_character_scale_percent(value: object) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_CHARACTER_SCALE_PERCENT
    return max(CHARACTER_SCALE_MIN_PERCENT, min(CHARACTER_SCALE_MAX_PERCENT, number))


def clamp_favorite_rotate_seconds(value: object) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_FAVORITE_ROTATE_SECONDS
    return max(FAVORITE_ROTATE_MIN_SECONDS, min(FAVORITE_ROTATE_MAX_SECONDS, number))


def scaled_window_size(base_size: tuple[int, int], percent: int) -> tuple[int, int]:
    percent = clamp_character_scale_percent(percent)
    scale = percent / 100
    width = max(40, round(base_size[0] * scale))
    height = max(40, round(base_size[1] * scale))
    return width, height


@dataclass(frozen=True)
class PetSettings:
    window_size: tuple[int, int]
    always_on_top: bool
    speech_interval_seconds: int
    edge_snap: bool
    autostart: bool
    motion_speed_percent: int = 100
    contract_name: str = "shouting"
    character_file: str = "qq_lulu_12.gif"
    character_scale_percent: int = DEFAULT_CHARACTER_SCALE_PERCENT
    favorite_rotate_enabled: bool = False
    favorite_rotate_seconds: int = DEFAULT_FAVORITE_ROTATE_SECONDS


@dataclass(frozen=True)
class PetAction:
    name: str
    file_path: Path | None
    file_paths: tuple[Path, ...]
    duration_ms: int
    weight: int
    lines: tuple[str, ...]
