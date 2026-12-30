from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from .care import FOODS
from .paths import resource_path

# 养成素材的播放约定与路径/缓存工具。
# 约定：全部动作 20fps（50ms/帧）、40 帧 = 2.0 秒；sleep 循环，其余单次；
# 动作帧与待机 GIF 统一按 256×256 逻辑画布渲染。
ANIMATION_FPS = 20
FRAME_INTERVAL_MS = 50
FRAME_COUNT = 40
ACTION_DURATION_MS = FRAME_INTERVAL_MS * FRAME_COUNT
CANVAS_SIZE = 256
LOOP_ACTIONS = frozenset({"sleep"})

CARE_ACTIONS: tuple[str, ...] = (
    "bath",
    "celebrate",
    "check_status",
    "eat_cake",
    "eat_coffee",
    "eat_fish",
    "eat_icecream",
    "eat_milktea",
    "eat_riceball",
    "play",
    "sleep",
    "wipe",
)
FOOD_ACTION_BY_ID = {food.id: food.action for food in FOODS}

BUBBLE_FRAME_COUNT = 6
BUBBLE_INTERVAL_MS = 120
IDLE_GIF_NAME = "lulu_care_idle.gif"


def care_dir() -> Path:
    return resource_path("assets", "care")


def actions_dir() -> Path:
    return care_dir() / "actions"


def idle_gif_path() -> Path:
    return resource_path("assets", "lulu_transparent_gifs", IDLE_GIF_NAME)


def action_frame_path(action: str, index: int) -> Path:
    return actions_dir() / f"{action}_{index:02d}.png"


def action_frame_paths(action: str) -> list[Path]:
    return [action_frame_path(action, index) for index in range(FRAME_COUNT)]


def action_preview_path(action: str) -> Path:
    return care_dir() / f"action_{action}.png"


def bubble_frame_paths() -> list[Path]:
    return [care_dir() / f"bubble_{index:02d}.png" for index in range(1, BUBBLE_FRAME_COUNT + 1)]


def icon_path(name: str) -> Path:
    """养成图标路径：name 不带 .png，例如 food_fish / care_bath / status_hunger / badge_dirty / level_3 / particle_heart。"""
    return care_dir() / f"{name}.png"


def action_available(action: str) -> bool:
    return action in CARE_ACTIONS and action_frame_path(action, FRAME_COUNT - 1).is_file()


def food_action(food_id: str) -> str:
    return FOOD_ACTION_BY_ID.get(food_id, "")


@lru_cache(maxsize=128)
def _pixmap_from_path(path_text: str, size: int) -> QPixmap:
    pixmap = QPixmap(path_text)
    if pixmap.isNull() or size <= 0:
        return pixmap
    if pixmap.width() != size or pixmap.height() != size:
        pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return pixmap


def load_pixmap(path: Path, size: int = 0) -> QPixmap:
    return _pixmap_from_path(str(path), int(size))


def load_icon(name: str, size: int = 0) -> QPixmap:
    """按名字加载养成图标；文件不存在时返回空 QPixmap（不抛异常）。"""
    path = icon_path(name)
    if not path.is_file():
        return QPixmap()
    return load_pixmap(path, size)


@lru_cache(maxsize=2)
def _load_sequence_cached(action: str, size: int) -> tuple[QPixmap, ...]:
    frames: list[QPixmap] = []
    for path in action_frame_paths(action):
        pixmap = load_pixmap(path, size)
        if pixmap.isNull():
            return ()
        frames.append(pixmap)
    return tuple(frames)


def load_sequence(action: str, size: int = CANVAS_SIZE) -> tuple[QPixmap, ...]:
    """加载一组动作序列帧（按需加载 + 最近两组缓存，避免 12 组常驻内存）。"""
    if not action_available(action):
        return ()
    return _load_sequence_cached(action, int(size))
