from __future__ import annotations

import math
import os
import random
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBitmap,
    QColor,
    QFont,
    QImage,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox, QWidget

from . import __version__
from .bubble import BubbleWidget
from .care import CareEngine, CareStore
from .care_assets import (
    BUBBLE_FRAME_COUNT,
    BUBBLE_INTERVAL_MS,
    CANVAS_SIZE,
    FRAME_INTERVAL_MS,
    LOOP_ACTIONS,
    bubble_frame_paths,
    idle_gif_path,
    load_icon,
    load_pixmap,
    load_sequence,
)
from .care_panel import CarePanel
from .character_gallery import (
    CharacterGalleryDialog,
    load_character_entries,
    load_favorites,
    migrate_legacy_gallery_data,
)
from .contract_dialog import ContractDialog
from .controller import PetController
from .focus_records import FocusRecord, FocusRecordStore
from .focus_records_dialog import FocusRecordsDialog
from .focus_timer import FocusTimerWidget
from .games.flappy_lulu import FlappyLuluWindow
from .games.greedy_lulu import GreedyLuluWindow
from .games.lulu_2048 import Lulu2048Window
from .games.merge_lulu import MERGE_LULU_WINDOW_SIZE, MergeLuluWindow
from .games.whack_lulu import WhackLuluWindow
from .interaction import DragIntentTracker
from .lan_protocol import LAN_PRANKS, PRANK_DURATION_SECONDS
from .laser_dot import LaserDotWidget
from .menu_style import apply_lulu_menu_style
from .models import (
    PetSettings,
    clamp_character_scale_percent,
    clamp_favorite_rotate_seconds,
    is_supported_character_file,
    scaled_window_size,
)
from .motion import CAT_TOY_SECONDS, POKE_FLY_SECONDS, DesktopBounds, MotionEngine, MotionFrame, MotionMode
from .native_window import remove_windows_frame_artifacts
from .paths import (
    project_root,
    resource_path,
    updates_dir,
    user_care_state_path,
    user_characters_dir,
    user_favorites_path,
)
from .prank_overlay import DEFAULT_ANCHORS, SCOOTER_ANCHORS, paint_prank_overlay
from .settings import SettingsStore
from .settings_dialog import CharacterSizeDialog, SettingsDialog
from .sticker_popup import StickerPopup
from .update_config import manifest_url
from .update_dialog import UpdateDialog
from .updater import UPDATER_EXE_NAME, launch_updater


LOW_QUALITY_STICKER_GIFS = {
    "lulu_transparent_15.gif",
    "lulu_transparent_16.gif",
    "lulu_transparent_17.gif",
    "lulu_transparent_19.gif",
    "lulu_transparent_20.gif",
}

STICKER_PLAYBACK_SPEED_PERCENT = 75
DEFAULT_CHARACTER_GIF = "qq_lulu_12.gif"
PROUD_CHARACTER_GIF = "lulu_transparent_09.gif"
SWIMMING_CHARACTER_GIF = "lulu_transparent_01.gif"
LIFTED_CHARACTER_GIF = "640 (1).gif"  # #4：戴绿帽趴着的小噜噜，拖拽时显示
PAJAMA_CHARACTER_GIF = "xhs_lulu_02.gif"
EXTRA_CHARACTER_GIFS = {
    "摩托噜噜": "qq_lulu_12.gif",
    "小鸭噜噜": "640 - 2026-05-14T123937.674.gif",
    "小象噜噜": "640 (81).gif",
    "野人噜噜": "640 (21).gif",
    "粉嘟嘟噜": "640 (94).gif",
    "霸王龙噜": "640 (98).gif",
}
FOCUS_MIN_STAGE_MINUTES = 12
FOCUS_MAX_STAGE_MINUTES = 25
FOCUS_STICKER_DURATION_MS = 2600
TREAT_HOP_SECONDS = 1.2
TREAT_HOP_HEIGHT = 18
CARE_PARTICLES = ("particle_heart", "particle_star", "particle_confetti", "particle_note", "particle_orange")
PRANK_DURATION_MS = int(PRANK_DURATION_SECONDS * 1000)
PRANK_KINDS = tuple(LAN_PRANKS)
LULU_2048_WINDOW_SIZE = (680, 620)
CHARACTER_SIZE_PRESETS = (
    ("迷你", 60),
    ("小", 80),
    ("标准", 100),
    ("大", 125),
    ("特大", 150),
)


class PetWindow(QWidget):
    def __init__(
        self,
        controller: PetController,
        settings: PetSettings,
        settings_store: SettingsStore | None = None,
        focus_record_store: FocusRecordStore | None = None,
        care_store: CareStore | None = None,
    ):
        super().__init__()
        self.controller = controller
        self.settings = settings
        self.settings_store = settings_store
        self.focus_record_store = focus_record_store or FocusRecordStore(resource_path("config", "focus_records.json"))
        self.care_store = care_store or CareStore(user_care_state_path())
        self.care: CareEngine = self.care_store.load()
        self._care_touched = False
        self._care_action: str | None = None
        self._care_frames: tuple[QPixmap, ...] = ()
        self._care_frame_index = 0
        self._care_pixmap = QPixmap()
        self._care_loop = False
        self._care_pending_celebrate = False
        self._care_sleeping = False
        self._care_form_active = False
        self._care_panel: CarePanel | None = None
        self._hovered = False
        self._particles: list[dict] = []
        self._bubble_frames: tuple[QPixmap, ...] = ()
        self._bubble_index = 0
        self._care_ui_elapsed = 0.0
        self._drag_offset = QPoint()
        self._press_global = QPoint()
        self._dragging = False
        self._drag_intent = DragIntentTracker()
        self._bubble = BubbleWidget()
        self._bubble.dismissed.connect(self._on_bubble_dismissed)
        self._sticker = StickerPopup()
        self._laser_dot = LaserDotWidget()
        self._always_on_top = settings.always_on_top
        self._has_been_shown = False
        self._motion_frame: MotionFrame | None = None
        self._movie: QMovie | None = None
        self._pixmap = QPixmap()
        self._sticker_movie: QMovie | None = None
        self._sticker_pixmap = QPixmap()
        self._sticker_active = False
        self._last_sticker_path: Path | None = None
        self._sticker_play_once = False
        self._next_sticker_index = 0
        self._resting = False
        self._motion_paused = False
        self._poke_flying_active = False
        self._poke_flying_started_at = 0.0
        self._poke_flight_pending = False
        self._chase_active = False
        self._chase_started_at = 0.0
        self._hop_active = False
        self._hop_started_at = 0.0
        self._hop_offset = 0
        self._hop_applied = 0
        self._prank_kind = ""
        self._prank_started_at = 0.0
        self._prank_timer = QTimer(self)
        self._prank_timer.setSingleShot(True)
        self._prank_timer.timeout.connect(self._clear_prank)
        self._focus_active = False
        self._focus_started_at = 0.0
        self._focus_started_wall_time: datetime | None = None
        self._focus_stage_seconds = FOCUS_MIN_STAGE_MINUTES * 60
        self._focus_stage_index = -1
        self._focus_character_asset: Path | None = None
        self._sticker_timer = QTimer(self)
        self._sticker_timer.setSingleShot(True)
        self._sticker_timer.timeout.connect(self._clear_sticker)
        self._sticker_assets = self._load_sticker_assets()
        self._focus_timer = FocusTimerWidget()
        self._focus_timer.finished_requested.connect(self.end_focus_mode)
        self._focus_records_dialog: FocusRecordsDialog | None = None
        self._active_game_window: (
            FlappyLuluWindow | GreedyLuluWindow | Lulu2048Window | MergeLuluWindow | WhackLuluWindow | None
        ) = None
        self._pre_game_visible = False
        self._pre_game_motion_paused = False
        self._character_key = ""
        self._rest_character_asset = resource_path("assets", "lulu_transparent_gifs", "qq_lulu_04.gif")
        self._default_character_asset = resource_path("assets", "lulu_transparent_gifs", DEFAULT_CHARACTER_GIF)
        self._proud_character_asset = resource_path("assets", "lulu_transparent_gifs", PROUD_CHARACTER_GIF)
        self._swimming_character_asset = resource_path("assets", "lulu_transparent_gifs", SWIMMING_CHARACTER_GIF)
        self._lifted_character_asset = resource_path("assets", "lulu_transparent_gifs", LIFTED_CHARACTER_GIF)
        self._pajama_character_asset = resource_path("assets", "lulu_transparent_gifs", PAJAMA_CHARACTER_GIF)
        self._extra_character_assets = {
            label: resource_path("assets", "lulu_transparent_gifs", filename)
            for label, filename in EXTRA_CHARACTER_GIFS.items()
        }
        care_idle_asset = idle_gif_path()
        if not care_idle_asset.is_file():
            care_idle_asset = self._default_character_asset
        self._character_assets = {
            "body": self._resolve_character_asset(settings.character_file),
            "lifted": self._lifted_character_asset,
            "rest": self._rest_character_asset,
            "care_idle": care_idle_asset,
        }
        self._focus_assets = [
            resource_path("assets", "lulu_FocusMode", f"{index}.gif")
            for index in range(1, 6)
        ]
        self._focus_finish_asset = resource_path("assets", "lulu_FocusMode", "6.gif")

        self.setWindowTitle("水豚噜噜")
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setWindowFlags(self._window_flags())
        initial_size = scaled_window_size(settings.window_size, settings.character_scale_percent)
        self.resize(*initial_size)
        self.motion = MotionEngine(
            self._desktop_bounds(),
            initial_size,
            speed_scale=settings.motion_speed_percent / 100,
        )
        self.move(self.motion.x, self.motion.y)
        self._motion_frame = self.motion.tick()
        self._apply_character_for_mode(self._motion_frame.mode)

        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._on_tick)
        self._tick_timer.start(55)
        self._care_timer = QTimer(self)
        self._care_timer.setInterval(FRAME_INTERVAL_MS)
        self._care_timer.timeout.connect(self._advance_care_action)
        self.lan_controller = None

        self._speech_timer = QTimer(self)
        self._speech_timer.timeout.connect(self._say_random_line)
        self._speech_timer.start(5000)

        self._favorite_rotate_timer = QTimer(self)
        self._favorite_rotate_timer.timeout.connect(self._rotate_favorite_character)
        self._sync_favorite_rotate_timer()

    def set_always_on_top(self, enabled: bool, *, save_settings: bool = True) -> None:
        self._always_on_top = enabled
        self.settings = replace(self.settings, always_on_top=enabled)
        if save_settings:
            self._save_settings()
        visible = self.isVisible()
        self.setWindowFlags(self._window_flags())
        if visible:
            self.show()
            self._remove_native_frame_artifacts()

    def toggle_visible(self) -> None:
        self.hide() if self.isVisible() else self.show()

    @property
    def motion_paused(self) -> bool:
        return self._motion_paused

    @property
    def focus_mode_active(self) -> bool:
        return self._focus_active

    def set_motion_paused(self, paused: bool) -> None:
        self._motion_paused = paused
        if not self._resting and not self._sticker_active and not self._focus_active:
            self._apply_character_for_mode(self.motion.mode)
        self.update()

    def trigger_random_action(self) -> None:
        mode = self.motion_random_mode()
        self.motion.start(mode)
        self._say_random_line(force=True)

    def trigger_rest(self) -> None:
        self._enter_rest_mode()
        self._bubble.show_message("噜噜提醒你休息一下。", self)

    def trigger_sticker(self) -> None:
        if self._focus_active or self._chase_active:
            return
        source = self._next_sticker_asset() if self._sticker_assets else self.controller.assets.random_file_path()
        self._load_sticker(source or self._character_assets["body"])

    # ---- 养成玩法 ----
    def open_care_panel(self) -> None:
        if self._focus_active:
            return
        if self.care.tick(time.time()):
            self._care_touched = True
        if self._care_panel is None:
            panel = CarePanel()
            panel.actionRequested.connect(self._on_care_panel_action)
            panel.closed.connect(self._on_care_panel_closed)
            self._care_panel = panel
        self._enter_care_form()
        self._care_panel.set_busy(bool(self._care_action))
        self._care_panel.refresh(self.care)
        self._care_panel.show_near(self)

    def _on_care_panel_action(self, action: str, food_id: str) -> None:
        self.start_care_action(action, food_id or None)

    def _on_care_panel_closed(self) -> None:
        """退出面板：默认状态直接切回原形象；仍在洗澡/睡觉等动作中则保留形态，点击噜噜一次后才恢复原形象。"""
        if self._care_action:
            return
        if self._care_form_active:
            self._leave_care_form()

    def _care_panel_visible(self) -> bool:
        return self._care_panel is not None and self._care_panel.isVisible()

    def start_care_action(self, action: str, food_id: str | None = None) -> bool:
        """触发一次养成互动：结算数值 → 播放 256 动作序列 → 播完回养成待机。"""
        if self._focus_active or self._dragging or self._active_game_window is not None:
            return False
        if self._care_action:
            if not self._care_sleeping:
                return False
            self.wake_up()
        if self._poke_flying_active or self._chase_active:
            return False
        now = time.time()
        outcome = self.care.act(action, food_id, now)
        if not outcome.ok:
            if outcome.reason:
                self._bubble.show_message(outcome.reason, self, duration_ms=2200)
            return False
        self._care_touched = True
        if self._resting:
            self._leave_rest_mode()
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_poke_flight()
        self._abort_chase()
        self._clear_sticker()
        self._enter_care_form()
        self._start_care_sequence(outcome.animation, loop=action == "sleep")
        self._care_sleeping = action == "sleep"
        self._care_pending_celebrate = bool(outcome.leveled_up)
        if action == "check_status":
            self._bubble.show_message(self._status_summary(), self, duration_ms=3200)
            self.open_care_panel()
        elif outcome.message:
            self._bubble.show_message(outcome.message, self, duration_ms=2600)
        self._save_care_state()
        self._refresh_care_panel()
        return True

    def wake_up(self) -> None:
        """叫醒正在哄睡的噜噜（点击、拖动或触发其它互动都会调用）。"""
        if not self._care_sleeping:
            return
        self._care_timer.stop()
        self._care_action = None
        self._care_frames = ()
        self._care_pixmap = QPixmap()
        self._care_loop = False
        self._care_sleeping = False
        outcome = self.care.wake(time.time())
        self._care_touched = True
        self._save_care_state()
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        if outcome.leveled_up:
            self._bubble.show_message(outcome.message, self, duration_ms=2600)
            self._spawn_celebration_particles()
            self._start_care_sequence("celebrate")
        else:
            self._bubble.show_message(outcome.message or "睡醒啦～精神满满！", self, duration_ms=2400)
        self._refresh_care_panel()
        self.update()

    def _start_care_sequence(self, action: str, *, loop: bool = False) -> None:
        frames = load_sequence(action)
        if not frames:
            self._finish_care_action()
            return
        self._care_action = action
        self._care_frames = frames
        self._care_frame_index = 0
        self._care_loop = bool(loop) or action in LOOP_ACTIONS
        self._care_pixmap = frames[0]
        self._bubble_frames = (
            tuple(load_pixmap(path, CANVAS_SIZE) for path in bubble_frame_paths()) if action == "bath" else ()
        )
        self._bubble_index = 0
        if action == "bath":
            self.clearMask()
        else:
            self._apply_alpha_mask(self._care_pixmap)
        self._care_timer.start()
        self.update()

    def _advance_care_action(self) -> None:
        if not self._care_action or not self._care_frames:
            self._care_timer.stop()
            return
        self._care_frame_index += 1
        if self._care_sleeping:
            if self.care.tick(time.time(), sleeping=True):
                self._care_touched = True
            if self.care.state.energy >= 100.0:
                self._finish_sleep_auto()
                return
        if self._care_frame_index >= len(self._care_frames):
            if self._care_loop:
                self._care_frame_index = 0
            else:
                if self._care_pending_celebrate:
                    self._care_pending_celebrate = False
                    self._care_action = None
                    self._care_frames = ()
                    self._spawn_celebration_particles()
                    self._start_care_sequence("celebrate")
                    return
                self._finish_care_action()
                return
        self._care_pixmap = self._care_frames[self._care_frame_index]
        self._bubble_index = (
            self._care_frame_index * FRAME_INTERVAL_MS // max(1, BUBBLE_INTERVAL_MS)
        ) % max(1, BUBBLE_FRAME_COUNT)
        if self._care_action == "bath" or self._particles:
            self.clearMask()
        else:
            self._apply_alpha_mask(self._care_pixmap)
        self.update()

    def _finish_sleep_auto(self) -> None:
        self._care_timer.stop()
        self._care_action = None
        self._care_frames = ()
        self._care_pixmap = QPixmap()
        self._care_loop = False
        self._care_sleeping = False
        self.care.wake(time.time())
        self._care_touched = True
        self._save_care_state()
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        self._bubble.show_message("睡饱啦～精神满满！", self, duration_ms=2400)
        self._refresh_care_panel()
        self.update()

    def _finish_care_action(self) -> None:
        self._care_timer.stop()
        self._care_action = None
        self._care_frames = ()
        self._care_pixmap = QPixmap()
        self._care_loop = False
        self._care_pending_celebrate = False
        self._care_sleeping = False
        self._bubble_frames = ()
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        self._refresh_care_panel()
        self.update()

    def _stop_care_action(self) -> None:
        self._care_timer.stop()
        self._care_action = None
        self._care_frames = ()
        self._care_pixmap = QPixmap()
        self._care_loop = False
        self._care_pending_celebrate = False
        self._care_sleeping = False
        self._particles = []
        self._bubble_frames = ()
        self._refresh_care_panel()

    def _enter_care_form(self) -> None:
        if self._resting:
            self._leave_rest_mode()
        if self._care_form_active:
            return
        self._care_form_active = True
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        self.update()

    def _leave_care_form(self) -> None:
        self._stop_care_action()
        if not self._care_form_active:
            return
        self._care_form_active = False
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        self.update()

    def _status_summary(self) -> str:
        snap = self.care.snapshot()
        level, name = self.care.level_info()
        return (
            f"饱食 {snap['hunger']} · 清洁 {snap['clean']} · 心情 {snap['mood']} · "
            f"精力 {snap['energy']} · 亲密度 {snap['bond']}（Lv.{level} {name}）"
        )

    def _save_care_state(self) -> None:
        try:
            self.care_store.save(self.care)
            self._care_touched = False
        except OSError:
            pass

    def _refresh_care_panel(self) -> None:
        if self._care_panel is not None and self._care_panel.isVisible():
            self._care_panel.set_busy(bool(self._care_action))
            self._care_panel.refresh(self.care)

    def _spawn_celebration_particles(self) -> None:
        now = time.monotonic()
        for index in range(18):
            self._particles.append(
                {
                    "kind": CARE_PARTICLES[index % len(CARE_PARTICLES)],
                    "x": random.uniform(0.2, 0.8),
                    "y": random.uniform(0.25, 0.55),
                    "vx": random.uniform(-0.18, 0.18),
                    "vy": random.uniform(-0.55, -0.25),
                    "born": now,
                    "life": random.uniform(0.9, 1.4),
                    "size": random.choice((15, 18, 20)),
                }
            )
        self.clearMask()

    def _advance_care_particles(self) -> None:
        if not self._particles:
            return
        now = time.monotonic()
        self._particles = [p for p in self._particles if now - p["born"] < p["life"]]
        self.update()

    def _paint_care_overlays(self, painter: QPainter) -> None:
        if self._care_action == "bath" and self._bubble_frames:
            bubble = self._bubble_frames[self._bubble_index % len(self._bubble_frames)]
            if not bubble.isNull():
                painter.save()
                painter.setOpacity(0.85)
                painter.drawPixmap(self._fit_rect(bubble.size()), bubble)
                painter.restore()
        now = time.monotonic()
        for particle in self._particles:
            age = (now - particle["born"]) / particle["life"]
            if age < 0 or age > 1:
                continue
            pixmap = load_icon(particle["kind"], particle["size"])
            if pixmap.isNull():
                continue
            x = particle["x"] * self.width() + particle["vx"] * self.width() * (now - particle["born"])
            y = particle["y"] * self.height() + particle["vy"] * self.height() * (now - particle["born"])
            painter.save()
            painter.setOpacity(max(0.0, 1.0 - age))
            painter.drawPixmap(int(x - particle["size"] / 2), int(y - particle["size"] / 2), pixmap)
            painter.restore()
        if self._hover_badge():
            badge_pixmap = load_icon(f"badge_{self._hover_badge()}", 30)
            if not badge_pixmap.isNull():
                painter.drawPixmap(4, 2, badge_pixmap)

    def _hover_badge(self) -> str:
        """头顶徽章只在鼠标移到形象上时显示。"""
        if not self._hovered or self._sticker_active or self._focus_active:
            return ""
        return self.care.badge(time.time())

    def enterEvent(self, event):  # noqa: N802 - Qt override
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802 - Qt override
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def trigger_poked(
        self,
        message: str = "",
        *,
        bubble_duration_ms: int = 10000,
        bubble_closable: bool = True,
    ) -> None:
        """被局域网小伙伴戳一戳：先弹气泡，气泡消失后让桌宠全屏随机弹跳乱飞约 10 秒再落地。

        飞行时气泡会跟着窗口乱飞、看不清，所以先等气泡消失再开始弹跳；
        无气泡文本时（例如直接触发）立即开始弹跳。
        """
        if self._focus_active or self._dragging or self._active_game_window is not None:
            return
        if self._resting:
            self._leave_rest_mode()
        self._cancel_treat_hop()
        self._abort_poke_flight()
        self._abort_chase()
        if not message:
            self._begin_poke_flight()
            return
        self._poke_flight_pending = True
        self._bubble.show_message(
            message, self, duration_ms=bubble_duration_ms, closable=bubble_closable
        )
        if not self._bubble.isVisible():
            # 窗口不可见等情况下气泡弹不出来，直接开始弹跳，避免一直等待。
            self._begin_poke_flight()

    def _on_bubble_dismissed(self) -> None:
        if not self._poke_flight_pending:
            return
        if not self.isVisible():
            self._poke_flight_pending = False
            return
        self._begin_poke_flight()

    def _abort_poke_flight(self) -> None:
        """打断等待/进行中的戳飞流程（拖拽、专注、休息等）。"""
        self._poke_flight_pending = False
        if self._poke_flying_active and self.motion.mode == MotionMode.FLYING:
            self.motion.end_flying()
        self._poke_flying_active = False

    def _begin_poke_flight(self) -> None:
        self._poke_flight_pending = False
        self._poke_flying_active = True
        self._poke_flying_started_at = time.monotonic()
        self.motion.start_flying()
        self._motion_frame = self.motion.tick()
        self.move(self._motion_frame.x, self._motion_frame.y)
        self._apply_character_for_mode(self._motion_frame.mode)
        self.update()

    def trigger_cat_toy(
        self,
        message: str = "",
        *,
        bubble_duration_ms: int = 8000,
        bubble_closable: bool = True,
    ) -> None:
        """被局域网小伙伴用逗噜棒逗：保持当前形象和大小，追着红点跑约 8 秒。"""
        if self._focus_active or self._dragging or self._active_game_window is not None:
            return
        if self._resting:
            self._leave_rest_mode()
        self._cancel_treat_hop()
        self._abort_poke_flight()
        self._abort_chase()
        self._chase_active = True
        self._chase_started_at = time.monotonic()
        self.motion.start_chasing()
        self._motion_frame = self.motion.tick()
        self.move(self._motion_frame.x, self._motion_frame.y)
        self._laser_dot.show_at(self.motion.laser_x, self.motion.laser_y)
        self._apply_character_for_mode(self._motion_frame.mode)
        if message:
            self._bubble.show_message(
                message, self, duration_ms=bubble_duration_ms, closable=bubble_closable
            )
        self.update()

    def _abort_chase(self) -> None:
        """打断进行中的逗噜棒追逐（拖拽、专注、休息、小游戏、隐藏等）。"""
        self._chase_active = False
        self._laser_dot.hide()
        if self.motion.mode == MotionMode.CHASING:
            self.motion.end_chasing()

    def _advance_chase(self) -> None:
        """逗噜棒追逐期间持续推进红点与桌宠，保持当前形象和窗口大小直到结束。"""
        if self._sticker_movie:
            self._sticker_movie.jumpToNextFrame()
        if (
            self.motion.mode == MotionMode.CHASING
            and self._chase_started_at
            and time.monotonic() - self._chase_started_at >= CAT_TOY_SECONDS
        ):
            # 以真实时间兜底：定时器被系统拖慢时也能在约 8 秒后准时停下。
            self.motion.end_chasing()
        if self.motion.mode == MotionMode.CHASING:
            self._motion_frame = self.motion.tick()
            self.move(self._motion_frame.x, self._motion_frame.y)
            self._laser_dot.move_to(self.motion.laser_x, self.motion.laser_y)
            self._apply_character_for_mode(self._motion_frame.mode)
        else:
            self._chase_active = False
            self._laser_dot.hide()
            self._motion_frame = MotionFrame(
                self.motion.mode,
                int(self.motion.x),
                int(self.motion.y),
                self.motion.frame_index,
                self.motion.facing,
            )
            self.move(self._motion_frame.x, self._motion_frame.y)
            self._apply_character_for_mode(self.motion.mode)
        self.update()

    def trigger_treat(
        self,
        message: str = "",
        *,
        bubble_duration_ms: int = 10000,
        bubble_closable: bool = True,
    ) -> None:
        """被局域网小伙伴投喂零食：冒泡并开心地跳两下，保持当前形象和大小。"""
        if self._focus_active or self._dragging or self._active_game_window is not None:
            return
        if self._resting:
            self._leave_rest_mode()
        if not (self._poke_flying_active or self._chase_active):
            self._cancel_treat_hop()
            self._hop_active = True
            self._hop_started_at = time.monotonic()
            self._hop_offset = 0
        if message:
            self._bubble.show_message(
                message, self, duration_ms=bubble_duration_ms, closable=bubble_closable
            )
        self.update()

    def _cancel_treat_hop(self) -> None:
        if self._hop_applied:
            self.move(self.x(), self.y() + self._hop_applied)
        self._hop_active = False
        self._hop_started_at = 0.0
        self._hop_offset = 0
        self._hop_applied = 0

    def _advance_treat_hop(self) -> None:
        """投喂后的开心两连跳：只改窗口纵向偏移，不换形象、不改大小。"""
        if not self._hop_active:
            return
        elapsed = time.monotonic() - self._hop_started_at
        if elapsed >= TREAT_HOP_SECONDS:
            self._hop_active = False
            self._hop_offset = 0
            return
        progress = elapsed / TREAT_HOP_SECONDS
        # |sin| 在一个周期里出现两次波峰，正好跳两下。
        self._hop_offset = int(round(abs(math.sin(progress * math.pi * 2)) * TREAT_HOP_HEIGHT))

    def _apply_hop_delta(self) -> None:
        """窗口本身不移动的分支（暂停/贴纸）里，把跳跃偏移补到窗口位置上。"""
        delta = self._hop_offset - self._hop_applied
        if delta:
            self.move(self.x(), self.y() - delta)
            self._hop_applied = self._hop_offset

    def trigger_prank(
        self,
        kind: str = "sunglasses",
        message: str = "",
        *,
        duration_ms: int = PRANK_DURATION_MS,
        bubble_duration_ms: int = 10000,
        bubble_closable: bool = True,
    ) -> None:
        """被局域网小伙伴恶作剧：临时戴上墨镜/圣诞帽或贴纸条，到时间自动消失。"""
        if self._focus_active or self._active_game_window is not None:
            return
        if kind not in PRANK_KINDS:
            kind = PRANK_KINDS[0]
        self._prank_kind = kind
        self._prank_started_at = time.monotonic()
        self._prank_timer.start(max(1, int(duration_ms)))
        # 覆盖层可能超出形象轮廓（例如帽檐），显示期间不用形象透明蒙版裁剪。
        self.clearMask()
        if message:
            self._bubble.show_message(
                message, self, duration_ms=bubble_duration_ms, closable=bubble_closable
            )
        self.update()

    def _clear_prank(self) -> None:
        if not self._prank_kind:
            self._prank_timer.stop()
            return
        self._prank_kind = ""
        self._prank_started_at = 0.0
        self._prank_timer.stop()
        if self._sticker_active and not self._sticker_pixmap.isNull():
            self._apply_alpha_mask(self._sticker_pixmap)
        elif not self._pixmap.isNull():
            self._apply_alpha_mask(self._pixmap)
        self.update()

    def _expire_prank_if_needed(self) -> None:
        if (
            self._prank_kind
            and self._prank_started_at
            and time.monotonic() - self._prank_started_at >= PRANK_DURATION_SECONDS
        ):
            self._clear_prank()

    def trigger_focus_mode(self) -> None:
        if self._focus_active:
            return
        self._leave_care_form()
        self._focus_active = True
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_poke_flight()
        self._abort_chase()
        self._focus_started_at = time.monotonic()
        self._focus_started_wall_time = datetime.now()
        self._focus_stage_seconds = random.randint(FOCUS_MIN_STAGE_MINUTES, FOCUS_MAX_STAGE_MINUTES) * 60
        self._focus_stage_index = -1
        self._resting = False
        self._dragging = False
        self._drag_intent.release()
        self._bubble.hide()
        self._clear_sticker()
        self.motion.start(MotionMode.IDLE, duration_ticks=999999)
        self.motion.x = self.motion.bounds.right - self.width()
        self.motion.y = self.motion.bounds.bottom - self.height()
        self._motion_frame = MotionFrame(
            MotionMode.IDLE,
            int(self.motion.x),
            int(self.motion.y),
            self.motion.frame_index,
            self.motion.facing,
        )
        self.move(self._motion_frame.x, self._motion_frame.y)
        self._update_focus_stage()
        self._focus_timer.show_for(self, 0)
        self.update()

    def end_focus_mode(self) -> None:
        if not self._focus_active:
            return
        focused_seconds = self._focus_elapsed_seconds()
        self._save_focus_record(focused_seconds)
        self._focus_active = False
        self._focus_started_wall_time = None
        self._focus_timer.hide()
        self._focus_stage_index = -1
        self._focus_character_asset = None
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        self._load_sticker(self._focus_finish_asset, duration_ms=FOCUS_STICKER_DURATION_MS, play_once=True)
        self._bubble.show_message(
            f"谢谢你陪本噜噜大王学习 {self._format_focus_duration(focused_seconds)}",
            self,
            duration_ms=FOCUS_STICKER_DURATION_MS,
        )

    def show_swimming_character(self) -> None:
        self._set_body_character(self._swimming_character_asset)

    def show_pajama_character(self) -> None:
        self._set_body_character(self._pajama_character_asset)

    def show_proud_character(self) -> None:
        self._set_body_character(self._proud_character_asset)

    def show_extra_character(self, label: str) -> None:
        self._set_body_character(self._extra_character_assets[label])

    def sign_contract(self) -> None:
        text, accepted = ContractDialog.get_contract_name(self.settings.contract_name, self)
        if not accepted:
            return
        contract_name = text.strip()[:12]
        if not contract_name:
            return
        self.settings = replace(self.settings, contract_name=contract_name)
        self.controller.set_contract_name(contract_name)
        self._save_settings()
        self._bubble.show_message("契约签订成功，噜噜以后会这样叫你。", self)

    def set_character_scale_percent(self, percent: int, *, save: bool = True) -> None:
        """Resize the pet (and its window) to the given scale percentage."""
        percent = clamp_character_scale_percent(percent)
        self.settings = replace(self.settings, character_scale_percent=percent)
        width, height = scaled_window_size(self.settings.window_size, percent)
        self.resize(width, height)
        self.motion.resize(width, height)
        rotation = self._motion_frame.rotation_degrees if self._motion_frame else 0
        self._motion_frame = MotionFrame(
            self.motion.mode,
            int(self.motion.x),
            int(self.motion.y),
            self.motion.frame_index,
            self.motion.facing,
            rotation,
        )
        self.move(self._motion_frame.x, self._motion_frame.y)
        self._apply_alpha_mask(self._sticker_pixmap if self._sticker_active else self._pixmap)
        self.update()
        if save:
            self._save_settings()

    def add_lan_menu(self, menu: QMenu) -> QMenu | None:
        if self.lan_controller is None:
            return None
        return self.lan_controller.add_menu(menu)

    def open_character_size_dialog(self) -> None:
        original = self.settings.character_scale_percent
        dialog = CharacterSizeDialog(original, self)
        dialog.percentChanged.connect(lambda value: self.set_character_scale_percent(value, save=False))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.set_character_scale_percent(original, save=False)
            return
        self.set_character_scale_percent(dialog.percent(), save=True)

    def add_character_size_menu(self, menu: QMenu) -> QMenu:
        size_menu = apply_lulu_menu_style(QMenu("形象大小", menu))
        current = self.settings.character_scale_percent
        group = QActionGroup(size_menu)
        group.setExclusive(True)
        for label, percent in CHARACTER_SIZE_PRESETS:
            action = QAction(f"{label}（{percent}%）", size_menu)
            action.setCheckable(True)
            action.setChecked(percent == current)
            action.triggered.connect(
                lambda checked=False, value=percent: self.set_character_scale_percent(value)
            )
            group.addAction(action)
            size_menu.addAction(action)
        size_menu.addSeparator()
        size_menu.addAction("自定义大小…", self.open_character_size_dialog)
        menu.addMenu(size_menu)
        return size_menu

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != dialog.Accepted:
            return
        self.settings = dialog.to_settings(self.settings)
        self.controller.speech_interval_seconds = self.settings.speech_interval_seconds
        self.motion.speed_scale = self.settings.motion_speed_percent / 100
        self.set_always_on_top(self.settings.always_on_top, save_settings=False)
        self.set_character_scale_percent(self.settings.character_scale_percent, save=False)
        self._save_settings()

    def motion_random_mode(self) -> MotionMode:
        return time_random_motion()

    def context_menu(self) -> QMenu:
        menu = apply_lulu_menu_style(QMenu(self))
        if self._focus_active:
            menu.addAction("结束专注模式", self.end_focus_mode)
            menu.addAction("学习记录", self.show_focus_records)
            menu.addSeparator()
            menu.addAction("退出", QApplication.instance().quit)
            return menu

        self.add_focus_mode_menu(menu)
        self.add_games_menu(menu)
        menu.addAction("照顾噜噜", self.open_care_panel)
        menu.addAction("休息一下", self.trigger_rest)
        menu.addAction("签订契约", self.sign_contract)
        self.add_character_change_menu(menu)
        self.add_character_size_menu(menu)
        self.add_lan_menu(menu)
        menu.addSeparator()

        visible_action = QAction("隐藏" if self.isVisible() else "显示", menu)
        visible_action.triggered.connect(self.toggle_visible)
        menu.addAction(visible_action)

        pause_action = QAction("暂停移动", menu)
        pause_action.setCheckable(True)
        pause_action.setChecked(self._motion_paused)
        pause_action.triggered.connect(self.set_motion_paused)
        menu.addAction(pause_action)

        top_action = QAction("保持置顶", menu)
        top_action.setCheckable(True)
        top_action.setChecked(self._always_on_top)
        top_action.triggered.connect(self.set_always_on_top)
        menu.addAction(top_action)

        menu.addAction("检查更新", self.check_for_updates)

        menu.addSeparator()
        menu.addAction("退出", QApplication.instance().quit)
        return menu

    def check_for_updates(self) -> None:
        dialog = UpdateDialog(__version__, manifest_url(), parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.staged_dir is None:
            return
        self._install_update(dialog.staged_dir, dialog.version_dir)

    def _install_update(self, staged_dir: Path, cleanup_dir: Path | None) -> None:
        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self,
                "检查更新",
                "源码开发模式下不会自动替换程序目录。",
            )
            return
        install_dir = project_root()
        try:
            launch_updater(
                install_dir / UPDATER_EXE_NAME,
                install_dir,
                staged_dir,
                updates_dir(),
                os.getpid(),
                cleanup_dir=cleanup_dir,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "检查更新", f"启动更新程序失败：{exc}")
            return
        QApplication.instance().quit()

    def add_character_change_menu(self, menu: QMenu) -> QMenu:
        change_menu = apply_lulu_menu_style(QMenu("更换形象", menu))
        change_menu.addAction("游泳噜噜", self.show_swimming_character)
        change_menu.addAction("睡衣噜噜", self.show_pajama_character)
        change_menu.addAction("得瑟噜噜", self.show_proud_character)
        for label in EXTRA_CHARACTER_GIFS:
            change_menu.addAction(label, lambda checked=False, label=label: self.show_extra_character(label))
        change_menu.addSeparator()
        migrate_legacy_gallery_data()
        gallery_entries = load_character_entries(
            resource_path("assets", "lulu_transparent_gifs"),
            user_characters_dir(),
        )
        change_menu.addAction(
            f"全部形象（{len(gallery_entries)}个）…",
            self.open_character_gallery,
        )
        menu.addMenu(change_menu)
        return change_menu

    def open_character_gallery(self) -> None:
        migrate_legacy_gallery_data()
        custom_dir = user_characters_dir()
        entries = load_character_entries(resource_path("assets", "lulu_transparent_gifs"), custom_dir)
        if not entries:
            return
        dialog = CharacterGalleryDialog(
            entries,
            current_file=self._character_assets["body"].name,
            parent=self,
            custom_dir=custom_dir,
            fallback_character=self._default_character_asset,
            rotate_enabled=bool(self.settings.favorite_rotate_enabled),
            rotate_seconds=self.settings.favorite_rotate_seconds,
        )
        # 点选卡片时即时换形象，图库窗口保持打开，可连续切换；关闭窗口用右上角 × 或「关闭」按钮。
        dialog.characterChosen.connect(self._apply_gallery_character)
        rotate_signal = getattr(dialog, "rotateSettingsChanged", None)
        if rotate_signal is not None:
            rotate_signal.connect(self._on_gallery_rotate_settings_changed)
        dialog.exec()

    def _apply_gallery_character(self, character_path: str) -> None:
        self._set_body_character(Path(character_path))

    def _favorite_character_paths(self) -> list[Path]:
        """按喜欢顺序（最近喜欢在前）返回仍存在的收藏形象文件。"""
        gifs_dir = resource_path("assets", "lulu_transparent_gifs")
        custom_dir = user_characters_dir()
        paths: list[Path] = []
        for name in load_favorites(user_favorites_path()):
            if not is_supported_character_file(name):
                continue
            candidate = gifs_dir / name
            if not candidate.is_file():
                candidate = custom_dir / name
            if candidate.is_file():
                paths.append(candidate)
        return paths

    def _sync_favorite_rotate_timer(self) -> None:
        interval = max(1000, clamp_favorite_rotate_seconds(self.settings.favorite_rotate_seconds) * 1000)
        if self.settings.favorite_rotate_enabled:
            self._favorite_rotate_timer.start(interval)
        else:
            self._favorite_rotate_timer.stop()

    def _on_gallery_rotate_settings_changed(self, enabled: bool, seconds: int) -> None:
        self.settings = replace(
            self.settings,
            favorite_rotate_enabled=bool(enabled),
            favorite_rotate_seconds=clamp_favorite_rotate_seconds(seconds),
        )
        self._save_settings()
        self._sync_favorite_rotate_timer()

    def _rotate_favorite_character(self) -> None:
        """自动轮播：在喜欢的形象间按顺序循环切换；专注/休息/拖拽/小游戏时不打扰。"""
        if self._focus_active or self._resting or self._dragging or self._active_game_window is not None:
            return
        if self._chase_active or self._poke_flying_active:
            # 追逐/戳飞期间保持当前形象，不自动轮播切换。
            return
        paths = self._favorite_character_paths()
        if not paths:
            return
        current_name = self._character_assets["body"].name
        index = next((i for i, path in enumerate(paths) if path.name == current_name), -1)
        next_path = paths[(index + 1) % len(paths)] if index >= 0 else paths[0]
        if next_path.name == current_name:
            return
        self._set_body_character(next_path, save=False)

    def add_focus_mode_menu(self, menu: QMenu, start_focus_callback=None) -> QMenu:
        focus_menu = apply_lulu_menu_style(QMenu("专注模式", menu))
        focus_menu.addAction("开始专注", start_focus_callback or self.trigger_focus_mode)
        focus_menu.addAction("学习记录", self.show_focus_records)
        menu.addMenu(focus_menu)
        return focus_menu

    def add_games_menu(self, menu: QMenu) -> QMenu:
        games_menu = apply_lulu_menu_style(QMenu("小游戏", menu))
        games_menu.addAction("打噜鼠", self.start_whack_lulu_game)
        games_menu.addAction("贪吃噜", self.start_greedy_lulu_game)
        games_menu.addAction("2048噜", self.start_lulu_2048_game)
        games_menu.addAction("Flappy Lulu", self.start_flappy_lulu_game)
        games_menu.addAction("合成大噜噜", self.start_merge_lulu_game)
        menu.addMenu(games_menu)
        return games_menu

    def start_whack_lulu_game(self) -> None:
        self._start_game_window(WhackLuluWindow)

    def start_greedy_lulu_game(self) -> None:
        self._start_game_window(GreedyLuluWindow)

    def start_lulu_2048_game(self) -> None:
        self._start_game_window(Lulu2048Window, full_screen=False)

    def start_flappy_lulu_game(self) -> None:
        self._start_game_window(FlappyLuluWindow)

    def start_merge_lulu_game(self) -> None:
        self._start_game_window(MergeLuluWindow, full_screen=False)

    def _start_game_window(self, game_window_class, *, full_screen: bool = True) -> None:
        if self._focus_active:
            return
        if self._active_game_window:
            self._active_game_window.raise_()
            self._active_game_window.activateWindow()
            return
        self._pre_game_visible = self.isVisible()
        self._pre_game_motion_paused = self._motion_paused
        self._leave_care_form()
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_poke_flight()
        self._abort_chase()
        self._bubble.hide()
        self._sticker.hide()
        self._clear_sticker()
        self.set_motion_paused(True)
        self.hide()
        game = game_window_class()
        game.finished.connect(self._restore_after_game)
        self._active_game_window = game
        if full_screen:
            game.showFullScreen()
        elif isinstance(game, MergeLuluWindow):
            self._show_game_windowed(game, *MERGE_LULU_WINDOW_SIZE)
        else:
            self._show_game_windowed(game, *LULU_2048_WINDOW_SIZE)

    def _show_game_windowed(self, game: QWidget, width: int, height: int) -> None:
        screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 1280, 720)
        margin = 32
        window_width = min(width, max(360, screen.width() - margin * 2))
        window_height = min(height, max(420, screen.height() - margin * 2))
        geometry = QRect(0, 0, window_width, window_height)
        geometry.moveCenter(screen.center())
        game.setGeometry(geometry)
        game.show()
        game.raise_()
        game.activateWindow()

    def show_focus_records(self) -> None:
        if self._focus_records_dialog:
            self._focus_records_dialog.close()
        self._focus_records_dialog = FocusRecordsDialog(
            self.focus_record_store.load(),
            self,
            record_store=self.focus_record_store,
        )
        self._focus_records_dialog.show()

    def mousePressEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            self._dragging = False
            self._drag_intent.press(self._press_global.x(), self._press_global.y())
            event.accept()
        elif event.button() == Qt.RightButton:
            self.context_menu().exec(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802 - Qt override
        if self._focus_active:
            event.accept()
            return
        if self._dragging and event.buttons() & Qt.LeftButton:
            self._move_drag(event.globalPosition().toPoint())
        elif event.buttons() & Qt.LeftButton:
            global_pos = event.globalPosition().toPoint()
            if self._drag_intent.move(global_pos.x(), global_pos.y()):
                if self._care_sleeping:
                    self.wake_up()
                self._leave_care_form()
                self._leave_rest_mode()
                self._cancel_treat_hop()
                self._abort_poke_flight()
                self._abort_chase()
                self._dragging = True
                self.controller.start_drag()
                self.motion.start_drag()
                self._move_drag(global_pos)
        event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt override
        if self._focus_active and event.button() == Qt.LeftButton:
            self._drag_intent.release()
            self._dragging = False
            event.accept()
            return
        if event.button() == Qt.LeftButton and self._care_sleeping and not self._dragging:
            self._drag_intent.release()
            self.wake_up()
            if self._care_form_active and not self._care_panel_visible():
                self._leave_care_form()
            event.accept()
            return
        if event.button() == Qt.LeftButton and self._dragging:
            self._drag_intent.release()
            self._dragging = False
            self.motion.release_drag()
            self.controller.end_drag()
            event.accept()
        elif event.button() == Qt.LeftButton:
            self._drag_intent.release()
            if self._care_form_active and not self._care_panel_visible():
                self._leave_care_form()
                event.accept()
                return
            self.controller.handle_click()
            event.accept()

    def mouseDoubleClickEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton:
            if self._focus_active:
                event.accept()
                return
            if self._care_sleeping:
                self._drag_intent.release()
                self.wake_up()
                if self._care_form_active and not self._care_panel_visible():
                    self._leave_care_form()
                event.accept()
                return
            if self._care_form_active and not self._care_panel_visible():
                self._drag_intent.release()
                self._leave_care_form()
                event.accept()
                return
            if self._care_action:
                event.accept()
                return
            self.controller.handle_click()
            self.trigger_sticker()
            self._say_random_line(force=True)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if self._care_action and not self._care_pixmap.isNull():
            self._paint_pixmap(painter, self._care_pixmap, self._motion_frame)
        elif self._sticker_active and not self._sticker_pixmap.isNull():
            self._paint_pixmap(painter, self._sticker_pixmap, self._motion_frame)
        elif self._motion_frame and not self._pixmap.isNull():
            self._paint_character(painter, self._motion_frame)
        else:
            self._paint_placeholder(painter)
        if self._prank_kind:
            self._paint_prank_overlay(painter)
        self._paint_care_overlays(painter)

    def _prank_anchor_profile(self):
        """恶作剧覆盖层锚点：默认摩托噜噜按实际五官位置校准，其余形象沿用居中比例。"""
        if self._sticker_active or self._character_key not in ("", "body"):
            return DEFAULT_ANCHORS
        body = self._character_assets.get("body")
        if body is not None and body.name == DEFAULT_CHARACTER_GIF:
            return SCOOTER_ANCHORS
        return DEFAULT_ANCHORS

    def _paint_prank_overlay(self, painter: QPainter) -> None:
        """恶作剧覆盖层：按当前形象绘制区域绘制墨镜/圣诞帽/告示牌（新素材风格）。"""
        if self._sticker_active and not self._sticker_pixmap.isNull():
            source_size = self._sticker_pixmap.size()
        elif not self._pixmap.isNull():
            source_size = self._pixmap.size()
        else:
            return
        target = self._fit_rect(source_size)
        paint_prank_overlay(painter, self._prank_kind, QRectF(target), self._prank_anchor_profile())

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self.save_state()
        self._stop_care_action()
        if self._care_panel is not None:
            self._care_panel.close()
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_poke_flight()
        self._abort_chase()
        self._bubble.hide()
        self._sticker.hide()
        self._clear_sticker()
        self._focus_timer.hide()
        event.accept()

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        self._has_been_shown = True
        self._remove_native_frame_artifacts()

    def hideEvent(self, event):  # noqa: N802 - Qt override
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_chase()
        self._bubble.hide()
        if self._care_panel is not None:
            self._care_panel.hide()
        super().hideEvent(event)

    def moveEvent(self, event):  # noqa: N802 - Qt override
        super().moveEvent(event)
        if hasattr(self._bubble, "follow_anchor"):
            self._bubble.follow_anchor(self)

    def _window_flags(self):
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint | Qt.BypassWindowManagerHint
        if self._always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        return flags

    def _remove_native_frame_artifacts(self) -> None:
        remove_windows_frame_artifacts(int(self.winId()))

    def _on_tick(self) -> None:
        self._advance_treat_hop()
        self._expire_prank_if_needed()
        if self.isVisible():
            if self.care.tick(time.time()):
                self._care_touched = True
            self._care_ui_elapsed += 0.055
            if self._care_ui_elapsed >= 0.5:
                self._care_ui_elapsed = 0.0
                self._refresh_care_panel()
        self._advance_care_particles()
        if self._care_action:
            self.update()
            return
        if self._focus_active:
            self._update_focus_stage()
            self._focus_timer.set_elapsed(self._focus_elapsed_seconds())
            self.update()
            return
        if self._poke_flying_active:
            self._advance_poke_flight()
            return
        if self._chase_active:
            self._advance_chase()
            return
        if self._sticker_active:
            if self._sticker_movie:
                self._sticker_movie.jumpToNextFrame()
            self._apply_hop_delta()
            self.update()
            return
        if self._resting:
            self.update()
            return
        if self._motion_paused:
            self._apply_hop_delta()
            self.update()
            return
        self._motion_frame = self.motion.tick()
        self.move(self._motion_frame.x, self._motion_frame.y - self._hop_offset)
        self._hop_applied = self._hop_offset
        self._apply_character_for_mode(self._motion_frame.mode)
        self.update()

    def _advance_poke_flight(self) -> None:
        """被戳飞期间不受暂停/贴纸阻挡，持续弹跳直到重新落回地面。"""
        if self._sticker_movie:
            self._sticker_movie.jumpToNextFrame()
        if (
            self.motion.mode == MotionMode.FLYING
            and self._poke_flying_started_at
            and time.monotonic() - self._poke_flying_started_at >= POKE_FLY_SECONDS
        ):
            # 以真实时间兜底：定时器被系统拖慢时也能在约 10 秒后准时落地。
            self.motion.end_flying()
        if self.motion.mode in (MotionMode.FLYING, MotionMode.FALLING):
            self._motion_frame = self.motion.tick()
            self.move(self._motion_frame.x, self._motion_frame.y)
            self._apply_character_for_mode(self._motion_frame.mode)
        if self.motion.mode not in (MotionMode.FLYING, MotionMode.FALLING):
            self._poke_flying_active = False
        self.update()

    def _move_drag(self, global_pos: QPoint) -> None:
        target = global_pos - self._drag_offset
        frame = self.motion.drag_to(target.x(), target.y())
        self._motion_frame = frame
        self.move(frame.x, frame.y)
        self._apply_character_for_mode(frame.mode)
        self.update()

    def _say_random_line(self, force: bool = False) -> None:
        if self._care_action or self._care_sleeping:
            return
        if self._poke_flight_pending or self._chase_active:
            # 等待戳一戳气泡或逗噜棒追逐期间不要用随机台词覆盖它
            return
        if self._has_been_shown and not self.isVisible():
            self._bubble.hide()
            return
        if force:
            line = self.controller.random_line(self.controller.current_action.name)
        else:
            line = self.controller.next_line(time.monotonic())
        self._bubble.show_message(line, self)

    def _paint_placeholder(self, painter: QPainter) -> None:
        body = QRect(28, 48, self.width() - 56, self.height() - 72)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(151, 111, 82))
        painter.drawRoundedRect(body, 38, 38)

        painter.setBrush(QColor(119, 86, 65))
        painter.drawEllipse(body.left() + 22, body.top() - 16, 30, 28)
        painter.drawEllipse(body.right() - 52, body.top() - 16, 30, 28)

        painter.setBrush(QColor(35, 25, 20))
        painter.drawEllipse(body.left() + 45, body.top() + 30, 8, 8)
        painter.drawEllipse(body.right() - 53, body.top() + 30, 8, 8)
        painter.setPen(QPen(QColor(45, 32, 24), 3))
        painter.drawArc(body.center().x() - 12, body.top() + 50, 24, 12, 180 * 16, 180 * 16)

    def _paint_character(self, painter: QPainter, frame: MotionFrame) -> None:
        self._paint_pixmap(painter, self._pixmap, frame)

    def _paint_pixmap(self, painter: QPainter, pixmap: QPixmap, frame: MotionFrame | None) -> None:
        target = self._fit_rect(pixmap.size())
        painter.save()
        if frame and frame.mode in (MotionMode.ROLL_LEFT, MotionMode.ROLL_RIGHT):
            painter.translate(self.rect().center())
            painter.rotate(frame.rotation_degrees)
            painter.translate(-self.rect().center())
        if frame and frame.facing > 0:
            painter.translate(self.width(), 0)
            painter.scale(-1, 1)
            target.moveLeft(self.width() - target.right())
        painter.drawPixmap(target, pixmap)
        painter.restore()

    def _fit_rect(self, source_size) -> QRect:
        source_w = max(1, source_size.width())
        source_h = max(1, source_size.height())
        scale = min(self.width() / source_w, self.height() / source_h)
        target_w = int(source_w * scale)
        target_h = int(source_h * scale)
        return QRect((self.width() - target_w) // 2, self.height() - target_h, target_w, target_h)

    def _apply_character_for_mode(self, mode: MotionMode) -> None:
        key = self._character_key_for_mode(mode)
        if key == self._character_key:
            return
        self._character_key = key
        scale_to = CANVAS_SIZE if key == "care_idle" else 0
        self._load_character(self._character_assets[key], scale_to=scale_to)

    def _character_key_for_mode(self, mode: MotionMode) -> str:
        if self._poke_flying_active:
            # 被戳飞的整个过程（含落地前的下落）都保持当前形象，不切举高形象。
            return "body"
        if self._chase_active:
            # 追逗噜棒时保持当前形象和大小，不切举高或表情形象。
            return "body"
        if self._care_form_active:
            return "care_idle"
        if self._motion_paused:
            return "body"
        if mode in (MotionMode.DRAGGED, MotionMode.FALLING):
            return "lifted"
        return "body"

    def _movie_from_file(self, path: Path) -> QMovie | None:
        """把 GIF 读入内存再交给 QMovie 播放，播放期间不占用文件句柄。

        Windows 上 QMovie 直接用文件路径会一直锁住 GIF，导致删除正在显示/刚显示过的
        自定义形象时报 WinError 32；改为 QBuffer 播放后可以随时删除文件。
        """
        try:
            data = QByteArray(Path(path).read_bytes())
        except OSError:
            return None
        movie = QMovie(self)
        buffer = QBuffer(movie)
        buffer.setData(data)
        if not buffer.open(QBuffer.OpenModeFlag.ReadOnly):
            movie.deleteLater()
            return None
        movie.setDevice(buffer)
        return movie

    def _release_character_movie(self) -> None:
        movie = self._movie
        self._movie = None
        if movie is not None:
            movie.stop()
            movie.deleteLater()

    def _load_character(self, path: Path, scale_to: int = 0) -> None:
        self._release_character_movie()
        self._pixmap = QPixmap()
        movie = self._movie_from_file(path)
        if movie is not None and movie.isValid():
            movie.frameChanged.connect(lambda _: self._set_character_frame(movie, scale_to))
            self._movie = movie
            movie.start()
            self._set_character_frame(movie, scale_to)
            return
        if movie is not None:
            movie.deleteLater()
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            if scale_to > 0 and (pixmap.width() != scale_to or pixmap.height() != scale_to):
                pixmap = pixmap.scaled(scale_to, scale_to, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pixmap = pixmap

    def _resolve_character_asset(self, file_name: str) -> Path:
        gifs_dir = resource_path("assets", "lulu_transparent_gifs")
        name = (file_name or "").strip()
        if is_supported_character_file(name):
            candidate = gifs_dir / name
            if candidate.is_file():
                return candidate
            # 用户自定义形象保存在桌宠目录的 config 下，升级覆盖程序不会丢。
            custom_candidate = user_characters_dir() / name
            if custom_candidate.is_file():
                return custom_candidate
        return self._default_character_asset

    def _save_settings(self) -> None:
        if not self.settings_store:
            return
        try:
            self.settings_store.save(self.settings)
        except OSError:
            pass

    def save_state(self) -> None:
        """Persist the current body character and contract name to disk."""
        self.settings = replace(
            self.settings,
            character_file=self._character_assets["body"].name,
        )
        self._save_settings()
        if self._care_touched:
            self._save_care_state()

    def _set_body_character(self, path: Path, *, save: bool = True) -> None:
        self._leave_care_form()
        if self._care_panel is not None:
            self._care_panel.hide()
        self._character_assets["body"] = path
        self.settings = replace(self.settings, character_file=path.name)
        self._resting = False
        self._clear_sticker()
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)
        if save:
            self._save_settings()
        timer = getattr(self, "_favorite_rotate_timer", None)
        if timer is not None and timer.isActive():
            # 手动切换或轮播切换后重新计时，避免刚切完马上又轮到下一张。
            timer.start(timer.interval())
        self.update()

    def _set_character_frame(self, movie: QMovie, scale_to: int = 0) -> None:
        pixmap = movie.currentPixmap()
        if scale_to > 0 and not pixmap.isNull():
            pixmap = pixmap.scaled(scale_to, scale_to, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._pixmap = pixmap
        if not self._sticker_active and not self._care_action:
            self._apply_alpha_mask(self._pixmap)
        self.update()

    def _load_sticker(self, path: Path, duration_ms: int = 2600, play_once: bool = False) -> None:
        self._clear_sticker()
        self._last_sticker_path = path
        self._sticker_play_once = play_once
        movie = self._movie_from_file(path)
        if movie is not None and movie.isValid():
            movie.setCacheMode(QMovie.CacheAll)
            movie.setSpeed(STICKER_PLAYBACK_SPEED_PERCENT)
            movie.frameChanged.connect(lambda _: self._set_sticker_frame(movie))
            self._sticker_movie = movie
            self._sticker_active = True
            movie.start()
            self._set_sticker_frame(movie)
        else:
            if movie is not None:
                movie.deleteLater()
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self._sticker_pixmap = pixmap
                self._sticker_active = True
        if self._sticker_active:
            self._sticker_timer.start(duration_ms)
            self.update()

    def _next_sticker_asset(self) -> Path:
        source = self._sticker_assets[self._next_sticker_index % len(self._sticker_assets)]
        self._next_sticker_index += 1
        return source

    def _load_sticker_assets(self) -> list[Path]:
        sticker_dir = resource_path("assets", "lulu_transparent_gifs")
        return [
            path
            for path in sorted(sticker_dir.glob("*.gif"))
            if path.name not in LOW_QUALITY_STICKER_GIFS
        ]

    def _enter_rest_mode(self) -> None:
        self._leave_care_form()
        self._cancel_treat_hop()
        self._clear_prank()
        self._abort_chase()
        self._resting = True
        self._poke_flying_active = False
        self._poke_flight_pending = False
        self._clear_sticker()
        self.motion.start(MotionMode.SLEEP, duration_ticks=999999)
        self.motion.x = self.motion.bounds.right - self.width()
        self.motion.y = self.motion.bounds.bottom - self.height()
        self._motion_frame = MotionFrame(
            MotionMode.SLEEP,
            int(self.motion.x),
            int(self.motion.y),
            self.motion.frame_index,
            self.motion.facing,
        )
        self.move(self._motion_frame.x, self._motion_frame.y)
        self._character_key = "rest"
        self._load_character(self._rest_character_asset)
        self.update()

    def _leave_rest_mode(self) -> None:
        if not self._resting:
            return
        self._resting = False
        self._character_key = ""
        self._apply_character_for_mode(self.motion.mode)

    def _set_sticker_frame(self, movie: QMovie) -> None:
        self._sticker_pixmap = movie.currentPixmap()
        self._apply_alpha_mask(self._sticker_pixmap)
        if self._sticker_play_once and movie.frameCount() > 0 and movie.currentFrameNumber() >= movie.frameCount() - 1:
            self._sticker_timer.start(max(1, movie.nextFrameDelay()))
        self.update()

    def _clear_sticker(self) -> None:
        if self._sticker_movie:
            self._sticker_movie.stop()
            self._sticker_movie.deleteLater()
        self._sticker_movie = None
        self._sticker_pixmap = QPixmap()
        self._sticker_active = False
        self._sticker_play_once = False
        if not self._pixmap.isNull():
            self._apply_alpha_mask(self._pixmap)
        self.update()

    def _apply_alpha_mask(self, pixmap: QPixmap) -> None:
        if self._prank_kind:
            # 恶作剧覆盖层（帽檐等）可能超出形象轮廓，显示期间不裁剪。
            self.clearMask()
            return
        if pixmap.isNull():
            self.clearMask()
            return
        target = self._fit_rect(pixmap.size())
        mask_image = QImage(self.size(), QImage.Format_Mono)
        mask_image.fill(0)
        mask_painter = QPainter(mask_image)
        mask_painter.drawPixmap(target, pixmap.mask())
        mask_painter.end()
        self.setMask(QBitmap.fromImage(mask_image))

    def _focus_elapsed_seconds(self) -> int:
        if not self._focus_active:
            return 0
        return max(0, int(time.monotonic() - self._focus_started_at))

    def _update_focus_stage(self) -> None:
        stage_index = min(self._focus_elapsed_seconds() // self._focus_stage_seconds, len(self._focus_assets) - 1)
        if stage_index == self._focus_stage_index:
            return
        self._focus_stage_index = stage_index
        self._focus_character_asset = self._focus_assets[stage_index]
        self._character_key = f"focus:{stage_index}"
        self._load_character(self._focus_character_asset)

    def _format_focus_duration(self, seconds: int) -> str:
        hours, remainder = divmod(max(0, int(seconds)), 3600)
        minutes, secs = divmod(remainder, 60)
        if hours:
            return f"{hours}小时{minutes:02d}分{secs:02d}秒"
        return f"{minutes}分{secs:02d}秒"

    def _save_focus_record(self, focused_seconds: int) -> None:
        if focused_seconds < 60:
            return
        started_at = self._focus_started_wall_time or datetime.now()
        ended_at = datetime.now()
        self.focus_record_store.add(
            FocusRecord(
                date=started_at.strftime("%Y-%m-%d"),
                start_time=started_at.strftime("%H:%M:%S"),
                end_time=ended_at.strftime("%H:%M:%S"),
                duration_seconds=max(0, int(focused_seconds)),
                duration_text=self._format_focus_duration(focused_seconds),
            )
        )

    def _restore_after_game(self) -> None:
        self.set_motion_paused(self._pre_game_motion_paused)
        if self._pre_game_visible:
            self.show()
        else:
            self.hide()
        self._active_game_window = None
        self._abort_poke_flight()
        self._abort_chase()

    def _desktop_bounds(self) -> DesktopBounds:
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen:
            return DesktopBounds(screen.left(), screen.top(), screen.width(), screen.height())
        return DesktopBounds(0, 0, 1280, 720)

    def _snap_to_screen_edge(self) -> None:
        screen = self.screen().availableGeometry() if self.screen() else None
        if not screen:
            return
        frame = self.frameGeometry()
        distances = {
            "left": abs(frame.left() - screen.left()),
            "right": abs(screen.right() - frame.right()),
            "top": abs(frame.top() - screen.top()),
            "bottom": abs(screen.bottom() - frame.bottom()),
        }
        edge = min(distances, key=distances.get)
        x, y = self.x(), self.y()
        if edge == "left":
            x = screen.left()
        elif edge == "right":
            x = screen.right() - self.width()
        elif edge == "top":
            y = screen.top()
        elif edge == "bottom":
            y = screen.bottom() - self.height()
        self.move(x, y)


def time_random_motion() -> MotionMode:
    from .motion import selectable_motion_modes

    return random.choice(selectable_motion_modes())
