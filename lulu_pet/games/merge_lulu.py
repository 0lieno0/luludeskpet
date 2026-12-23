from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImageReader,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QPushButton, QWidget

from ..paths import resource_path


TIER_COUNT = 11
TIER_FILES = (
    "640 (1).gif",
    "640 (94).gif",
    "xhs_lulu_02.gif",
    "lulu_transparent_01.gif",
    "640 (81).gif",
    "lulu_transparent_09.gif",
    "640 - 2026-05-14T123937.674.gif",
    "640 (21).gif",
    "640 (98).gif",
    "lulu_transparent_18.gif",
    "qq_lulu_12.gif",
)
TIER_RADII = (15.0, 20.0, 25.0, 31.0, 37.0, 44.0, 51.0, 59.0, 68.0, 78.0, 90.0)
TIER_RING_COLORS = (
    "#C9A176",
    "#C79B69",
    "#C4905D",
    "#BF8552",
    "#BA7A48",
    "#B46F40",
    "#AE643B",
    "#A85936",
    "#A14E32",
    "#9A442F",
    "#D9A441",
)

FIELD_WIDTH = 392
FIELD_HEIGHT = 552
FIELD_MARGIN_X = 14
FIELD_TOP = 74
FIELD_MARGIN_BOTTOM = 14
MERGE_LULU_WINDOW_SIZE = (420, 640)
TICK_INTERVAL_MS = 16
KEY_AIM_STEP = 22.0

DANGER_LINE_Y = 52.0
SPAWN_GRACE_SECONDS = 1.2
DANGER_DURATION_SECONDS = 1.5
STATIONARY_SPEED = 14.0

GRAVITY = 1500.0
RESTITUTION = 0.42
WALL_RESTITUTION = 0.34
BOUNCE_THRESHOLD = 90.0
BALL_FRICTION = 0.2
FLOOR_FRICTION = 0.995
SUBSTEPS = 2
COLLISION_ITERATIONS = 6
LOW_SPEED_SLEEP = 9.0
WAKE_SPEED = 24.0
SLEEP_DELAY_SECONDS = 0.3
CONTACT_DAMPING = 0.4
CONTACT_DAMPING_SPEED = 220.0
# 支撑接触只压制法向速度；切向保留让球能沿坡滑下（滚动摩擦）。
CONTACT_TANGENT_DAMPING = 0.85
# 静摩擦：被两侧以上托住（凹槽）时坡面与水平夹角小于 atan(0.7)≈35° 能停住；
# 只靠单颗球托着时几乎无摩擦（约 11°），偏一点就会沿球面滑下去。
CONTACT_STATIC_FRICTION = 0.7
CONTACT_SINGLE_FRICTION = 0.2
CONTACT_GRIP_SPEED = 30.0

DROP_COOLDOWN_SECONDS = 0.6
DROP_HANG_GUARD_SECONDS = 0.8
DROP_TOP_PADDING = 6.0
DROP_JITTER_X = 1.0
DROP_JITTER_VX = 8.0
DROP_WEIGHTS = ((1, 0.4), (2, 0.3), (3, 0.2), (4, 0.1))

MERGE_CONTACT_TOLERANCE = 1.0
MERGE_LOCK_SECONDS = 0.08
MERGE_POP_SECONDS = 0.34
IMPACT_SQUASH_SECONDS = 0.24
MERGE_WOBBLE_X = 0.17
MERGE_WOBBLE_Y = 0.22
IMPACT_SQUASH_X = 0.12
IMPACT_SQUASH_Y = 0.16
FLASH_SECONDS = 0.35

COMBO_WINDOW_SECONDS = 1.5
COMBO_STEP = 0.1
COMBO_MAX_MULTIPLIER = 2.0
MAX_LEVEL_BONUS = 200
CELEBRATION_SECONDS = 2.2


def radius_for_level(level: int) -> float:
    clamped = max(1, min(TIER_COUNT, int(level)))
    return TIER_RADII[clamped - 1]


@dataclass
class MergeBall:
    x: float
    y: float
    level: int
    vx: float = 0.0
    vy: float = 0.0
    age: float = 0.0
    merge_lock: float = 0.0
    sleeping: bool = False
    sleep_timer: float = 0.0
    dropped: bool = False
    pop_age: float = -1.0
    squash_age: float = -1.0

    @property
    def radius(self) -> float:
        return radius_for_level(self.level)

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    @property
    def top(self) -> float:
        return self.y - self.radius


@dataclass
class MergeFlash:
    x: float
    y: float
    radius: float
    age: float = 0.0


class MergeWorld:
    """合成大噜噜的纯逻辑层：不依赖 Qt，传入固定 seed 即可复现整局。"""

    def __init__(self, width: float = FIELD_WIDTH, height: float = FIELD_HEIGHT, *, seed: int | None = None):
        self.width = float(width)
        self.height = float(height)
        self._seed = seed
        self.rng = random.Random(seed)
        self.balls: list[MergeBall] = []
        self.flashes: list[MergeFlash] = []
        self.score = 0
        self.combo_count = 0
        self.best_combo = 0
        self.max_level = 1
        self.reached_max = False
        self.celebration_timer = 0.0
        self.game_over = False
        self.danger_time = 0.0
        self.drop_cooldown = 0.0
        self.time = 0.0
        self._last_merge_time = -math.inf
        self.next_level = 1
        self.reset()

    def reset(self) -> None:
        self.rng = random.Random(self._seed) if self._seed is not None else random.Random()
        self.balls = []
        self.flashes = []
        self.score = 0
        self.combo_count = 0
        self.best_combo = 0
        self.max_level = 1
        self.reached_max = False
        self.celebration_timer = 0.0
        self.game_over = False
        self.danger_time = 0.0
        self.drop_cooldown = 0.0
        self.time = 0.0
        self._last_merge_time = -math.inf
        self.next_level = self._pick_level()

    def resize(self, width: float, height: float) -> None:
        self.width = float(width)
        self.height = float(height)
        for ball in self.balls:
            radius = ball.radius
            ball.x = min(max(ball.x, radius), max(radius, self.width - radius))
            ball.y = min(max(ball.y, radius), max(radius, self.height - radius))

    @property
    def active_combo(self) -> int:
        if self.combo_count <= 0:
            return 0
        if self.time - self._last_merge_time > COMBO_WINDOW_SECONDS:
            return 0
        return self.combo_count

    @property
    def combo_multiplier(self) -> float:
        combo = self.active_combo
        if combo <= 0:
            return 1.0
        return min(1.0 + COMBO_STEP * (combo - 1), COMBO_MAX_MULTIPLIER)

    def spawn_ball(
        self,
        x: float,
        y: float,
        level: int,
        *,
        vx: float = 0.0,
        vy: float = 0.0,
        dropped: bool = False,
        age: float = 0.0,
    ) -> MergeBall:
        level = max(1, min(TIER_COUNT, int(level)))
        ball = MergeBall(
            x=float(x),
            y=float(y),
            level=level,
            vx=float(vx),
            vy=float(vy),
            age=float(age),
            dropped=dropped,
        )
        self.balls.append(ball)
        return ball

    def drop(self, x: float, *, level: int | None = None) -> MergeBall | None:
        if self.game_over or self.drop_cooldown > 0:
            return None
        if level is None:
            chosen = self.next_level
            self.next_level = self._pick_level()
        else:
            chosen = max(1, min(TIER_COUNT, int(level)))
        radius = radius_for_level(chosen)
        clamped_x = min(max(float(x), radius), max(radius, self.width - radius))
        vx = 0.0
        if DROP_JITTER_X > 0 or DROP_JITTER_VX > 0:
            clamped_x = min(
                max(clamped_x + self.rng.uniform(-DROP_JITTER_X, DROP_JITTER_X), radius),
                max(radius, self.width - radius),
            )
            vx = self.rng.uniform(-DROP_JITTER_VX, DROP_JITTER_VX)
        ball = self.spawn_ball(clamped_x, radius + DROP_TOP_PADDING, chosen, vx=vx, dropped=True)
        self.drop_cooldown = DROP_COOLDOWN_SECONDS
        return ball

    def step(self, dt: float) -> None:
        if dt <= 0:
            return
        self.time += dt
        self.drop_cooldown = max(0.0, self.drop_cooldown - dt)
        if self.celebration_timer > 0:
            self.celebration_timer = max(0.0, self.celebration_timer - dt)
        for flash in self.flashes:
            flash.age += dt
        self.flashes = [flash for flash in self.flashes if flash.age < FLASH_SECONDS]
        if self.game_over:
            return
        substep = dt / SUBSTEPS
        for _ in range(SUBSTEPS):
            self._advance_balls(substep)
            for _ in range(COLLISION_ITERATIONS):
                self._resolve_merges()
                self._resolve_collisions()
            for ball in self.balls:
                self._apply_bounds(ball)
            supports = self._compute_supports()
            self._apply_contact_damping(supports)
            self._update_sleep(substep, supports)
            if self.game_over:
                break
        self._update_danger(dt)

    def _pick_level(self) -> int:
        roll = self.rng.random()
        cumulative = 0.0
        for level, weight in DROP_WEIGHTS:
            cumulative += weight
            if roll < cumulative:
                return level
        return DROP_WEIGHTS[-1][0]

    def _advance_balls(self, h: float) -> None:
        for ball in self.balls:
            ball.age += h
            if ball.merge_lock > 0:
                ball.merge_lock = max(0.0, ball.merge_lock - h)
            if ball.pop_age >= 0:
                ball.pop_age += h
                if ball.pop_age >= MERGE_POP_SECONDS:
                    ball.pop_age = -1.0
            if ball.squash_age >= 0:
                ball.squash_age += h
                if ball.squash_age >= IMPACT_SQUASH_SECONDS:
                    ball.squash_age = -1.0
            if ball.sleeping:
                continue
            ball.vy += GRAVITY * h
            ball.x += ball.vx * h
            ball.y += ball.vy * h
            self._apply_bounds(ball)
            self._apply_hang_guard(ball)

    def _apply_hang_guard(self, ball: MergeBall) -> None:
        if not ball.dropped or ball.age >= DROP_HANG_GUARD_SECONDS:
            return
        if ball.y - ball.radius <= DROP_TOP_PADDING + 2.0 and ball.speed < 6.0:
            ball.vy = 260.0

    def _apply_bounds(self, ball: MergeBall) -> None:
        radius = ball.radius
        if ball.x < radius:
            ball.x = radius
            if ball.vx < 0:
                ball.vx = -ball.vx * WALL_RESTITUTION
        elif ball.x > self.width - radius:
            ball.x = max(radius, self.width - radius)
            if ball.vx > 0:
                ball.vx = -ball.vx * WALL_RESTITUTION
        if ball.y < radius:
            ball.y = radius
            if ball.vy < 0:
                ball.vy = -ball.vy * WALL_RESTITUTION
        elif ball.y > self.height - radius:
            ball.y = max(radius, self.height - radius)
            if ball.vy > 0:
                if ball.vy > 40.0:
                    if ball.vy > 160.0:
                        ball.squash_age = 0.0
                    ball.vy = -ball.vy * RESTITUTION
                else:
                    ball.vy = 0.0
                ball.vx *= FLOOR_FRICTION

    def _resolve_merges(self) -> None:
        balls = self.balls
        count = len(balls)
        if count < 2:
            return
        used: set[int] = set()
        created: list[MergeBall] = []
        for i in range(count):
            if i in used:
                continue
            a = balls[i]
            if a.merge_lock > 0 or a.level >= TIER_COUNT:
                continue
            limit = (a.radius + a.radius + MERGE_CONTACT_TOLERANCE) ** 2
            for j in range(i + 1, count):
                if j in used:
                    continue
                b = balls[j]
                if b.level != a.level or b.merge_lock > 0:
                    continue
                dx = b.x - a.x
                dy = b.y - a.y
                if dx * dx + dy * dy > limit:
                    continue
                used.add(i)
                used.add(j)
                created.append(self._merge_pair(a, b))
                break
        if used:
            self.balls = [ball for index, ball in enumerate(balls) if index not in used] + created

    def _merge_pair(self, a: MergeBall, b: MergeBall) -> MergeBall:
        new_level = a.level + 1
        radius_a, radius_b = a.radius, b.radius
        total = radius_a + radius_b
        new_radius = radius_for_level(new_level)
        x = (a.x * radius_b + b.x * radius_a) / total
        y = (a.y * radius_b + b.y * radius_a) / total
        x = min(max(x, new_radius), max(new_radius, self.width - new_radius))
        y = min(max(y, new_radius), max(new_radius, self.height - new_radius))
        new_ball = MergeBall(
            x=x,
            y=y,
            level=new_level,
            vx=(a.vx + b.vx) * 0.5,
            vy=(a.vy + b.vy) * 0.5,
            age=0.0,
            merge_lock=MERGE_LOCK_SECONDS,
            pop_age=0.0,
        )
        self.flashes.append(MergeFlash(x=x, y=y, radius=new_radius))
        if self.time - self._last_merge_time <= COMBO_WINDOW_SECONDS:
            self.combo_count += 1
        else:
            self.combo_count = 1
        self._last_merge_time = self.time
        self.best_combo = max(self.best_combo, self.combo_count)
        multiplier = min(1.0 + COMBO_STEP * (self.combo_count - 1), COMBO_MAX_MULTIPLIER)
        base_score = 10 * (new_level - 1)
        gain = int(round(base_score * multiplier))
        if new_level == TIER_COUNT and not self.reached_max:
            self.reached_max = True
            gain += MAX_LEVEL_BONUS
            self.celebration_timer = CELEBRATION_SECONDS
        self.score += gain
        self.max_level = max(self.max_level, new_level)
        for ball in self.balls:
            if ball is a or ball is b:
                continue
            dx = ball.x - x
            dy = ball.y - y
            reach = ball.radius + new_radius + 8.0
            if dx * dx + dy * dy <= reach * reach:
                ball.sleeping = False
                ball.sleep_timer = 0.0
        return new_ball

    def _resolve_collisions(self) -> None:
        balls = self.balls
        count = len(balls)
        for i in range(count):
            a = balls[i]
            radius_a = a.radius
            inv_a = 1.0 / (radius_a * radius_a)
            for j in range(i + 1, count):
                b = balls[j]
                radius_b = b.radius
                dx = b.x - a.x
                dy = b.y - a.y
                radius_sum = radius_a + radius_b
                dist2 = dx * dx + dy * dy
                if dist2 >= radius_sum * radius_sum:
                    continue
                dist = math.sqrt(dist2)
                if dist <= 1e-6:
                    nx, ny = 0.0, -1.0
                    dist = 1e-6
                else:
                    nx, ny = dx / dist, dy / dist
                overlap = radius_sum - dist
                inv_b = 1.0 / (radius_b * radius_b)
                inv_sum = inv_a + inv_b
                correction = overlap / inv_sum
                a.x -= nx * correction * inv_a
                a.y -= ny * correction * inv_a
                b.x += nx * correction * inv_b
                b.y += ny * correction * inv_b
                rvx = b.vx - a.vx
                rvy = b.vy - a.vy
                vn = rvx * nx + rvy * ny
                if vn >= 0:
                    continue
                restitution = RESTITUTION if -vn > BOUNCE_THRESHOLD else 0.0
                if -vn > 320.0:
                    a.squash_age = 0.0
                    b.squash_age = 0.0
                impulse = -(1.0 + restitution) * vn / inv_sum
                a.vx -= impulse * inv_a * nx
                a.vy -= impulse * inv_a * ny
                b.vx += impulse * inv_b * nx
                b.vy += impulse * inv_b * ny
                tx, ty = -ny, nx
                vt = (b.vx - a.vx) * tx + (b.vy - a.vy) * ty
                friction = -vt / inv_sum
                limit = BALL_FRICTION * impulse
                friction = max(-limit, min(limit, friction))
                a.vx -= friction * inv_a * tx
                a.vy -= friction * inv_a * ty
                b.vx += friction * inv_b * tx
                b.vy += friction * inv_b * ty

    def _compute_supports(self) -> list[tuple[bool, float, float, int]]:
        """返回每个球的支撑情况：(是否有支撑, 支撑法向 x, 支撑法向 y, 支撑接触数)。

        支撑法向由支撑物指向球心（朝上），用于把速度拆成法向/切向分量。
        """
        balls = self.balls
        count = len(balls)
        supports: list[tuple[bool, float, float, int]] = [(False, 0.0, -1.0, 0)] * count
        for i in range(count):
            a = balls[i]
            nx_total = 0.0
            ny_total = 0.0
            contacts = 0
            if a.y + a.radius >= self.height - 0.5:
                nx_total, ny_total = 0.0, -1.0
                contacts += 1
            for j in range(count):
                if i == j:
                    continue
                b = balls[j]
                dy = b.y - a.y
                if dy <= 0:
                    continue
                dx = b.x - a.x
                reach = a.radius + b.radius + 0.5
                dist2 = dx * dx + dy * dy
                if dist2 > reach * reach:
                    continue
                dist = math.sqrt(dist2) or 1e-6
                if dy / dist < 0.35:
                    continue
                # 由支撑球指向本球的法向：本球被托住的方向（朝上）。
                nx_total += (a.x - b.x) / dist
                ny_total += (a.y - b.y) / dist
                contacts += 1
            length = math.hypot(nx_total, ny_total)
            if contacts and length > 1e-6:
                supports[i] = (True, nx_total / length, ny_total / length, contacts)
        return supports

    def _apply_contact_damping(self, supports: list[tuple[bool, float, float, int]]) -> None:
        """对有支撑的球做接触阻尼：压住法向速度，切向按摩擦角决定锁住或滑落。"""
        for index, ball in enumerate(self.balls):
            supported, nx, ny, contacts = supports[index]
            if not supported or ball.sleeping or ball.speed >= CONTACT_DAMPING_SPEED:
                continue
            tx, ty = -ny, nx
            vn = (ball.vx * nx + ball.vy * ny) * CONTACT_DAMPING
            vt = ball.vx * tx + ball.vy * ty
            friction = CONTACT_STATIC_FRICTION if contacts >= 2 else CONTACT_SINGLE_FRICTION
            if abs(vt) < CONTACT_GRIP_SPEED and abs(nx) <= friction * abs(ny):
                # 缓坡 / 凹槽：静摩擦足够，切向速度直接锁住，球能稳定叠住。
                vt = 0.0
            else:
                # 陡坡或单球托着：切向保留，球沿斜面滑下去。
                vt *= CONTACT_TANGENT_DAMPING
            ball.vx = vn * nx + vt * tx
            ball.vy = vn * ny + vt * ty

    def _update_sleep(self, h: float, supports: list[tuple[bool, float, float, int]]) -> None:
        for index, ball in enumerate(self.balls):
            supported = supports[index][0]
            speed = ball.speed
            if ball.sleeping:
                if not supported or speed > WAKE_SPEED:
                    ball.sleeping = False
                    ball.sleep_timer = 0.0
                else:
                    ball.vx = 0.0
                    ball.vy = 0.0
                continue
            if supported and speed < LOW_SPEED_SLEEP:
                ball.sleep_timer += h
                if ball.sleep_timer >= SLEEP_DELAY_SECONDS:
                    ball.sleeping = True
                    ball.vx = 0.0
                    ball.vy = 0.0
            else:
                ball.sleep_timer = 0.0

    def _update_danger(self, dt: float) -> None:
        if self.game_over:
            return
        for ball in self.balls:
            if ball.age < SPAWN_GRACE_SECONDS:
                continue
            if ball.top >= DANGER_LINE_Y:
                continue
            if ball.speed >= STATIONARY_SPEED:
                continue
            self.danger_time += dt
            if self.danger_time >= DANGER_DURATION_SECONDS:
                self.danger_time = DANGER_DURATION_SECONDS
                self.game_over = True
            return
        self.danger_time = 0.0


class MergeLuluWindow(QWidget):
    finished = Signal()

    def __init__(
        self,
        *,
        play_area: QRect | None = None,
        record_path: Path | None = None,
        seed: int | None = None,
        asset_dir: Path | None = None,
    ):
        super().__init__()
        self.record_path = record_path or resource_path("config", "merge_lulu_records.json")
        self._asset_dir = asset_dir or resource_path("assets", "lulu_transparent_gifs")
        self._play_area = QRect(play_area) if play_area else None
        self._seed = seed
        self.high_score = 0
        self.best_level = 0
        self.best_combo = 0
        self.games_played = 0
        self.new_record = False
        self.results_visible = False
        self._closed_signal_emitted = False
        self._pixmaps: dict[int, QPixmap] = {}
        self._drag_offset: QPoint | None = None
        self._aim_x = FIELD_WIDTH / 2.0
        self._last_tick = 0.0
        self._load_records()

        self.setWindowTitle("合成大噜噜")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)

        self._again_button = QPushButton("再来一局", self)
        self._again_button.clicked.connect(self.restart_game)
        self._close_button = QPushButton("回到桌面", self)
        self._close_button.clicked.connect(self.close)
        self._style_result_button(self._again_button, primary=True)
        self._style_result_button(self._close_button, primary=False)
        self._set_result_buttons_visible(False)

        self._window_close_button = QPushButton("\u00d7", self)
        self._window_close_button.setObjectName("mergeWindowCloseButton")
        self._window_close_button.setFixedSize(28, 28)
        self._window_close_button.setCursor(Qt.PointingHandCursor)
        self._window_close_button.setToolTip("关闭游戏")
        self._window_close_button.setFocusPolicy(Qt.NoFocus)
        self._window_close_button.setStyleSheet(
            "QPushButton#mergeWindowCloseButton {"
            " background: #FFF8E8; color: #7B4D32; border: 1px solid #C9A176;"
            " border-radius: 13px; font-size: 17px; font-weight: 700; padding: 0 0 2px 0;"
            "}"
            "QPushButton#mergeWindowCloseButton:hover { background: #F5D39B; border-color: #B07A4F; }"
            "QPushButton#mergeWindowCloseButton:pressed { background: #E8D2AE; }"
        )
        self._window_close_button.clicked.connect(self.close)

        self.world = MergeWorld(FIELD_WIDTH, FIELD_HEIGHT, seed=seed)
        self._sync_aim()
        if self._play_area:
            self.setGeometry(self._play_area)
        else:
            self.resize(*MERGE_LULU_WINDOW_SIZE)
        self._sync_world_size()
        self._position_window_controls()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(TICK_INTERVAL_MS)
        self._tick_timer.timeout.connect(self._on_tick)
        self._hud_timer = QTimer(self)
        self._hud_timer.setInterval(80)
        self._hud_timer.timeout.connect(self.update)

    def restart_game(self) -> None:
        self.world.reset()
        self.world.resize(self._field_rect().width(), self._field_rect().height())
        self.results_visible = False
        self.new_record = False
        self._closed_signal_emitted = False
        self._set_result_buttons_visible(False)
        self._aim_x = self.world.width / 2.0
        self._sync_aim()
        self._last_tick = 0.0
        self._tick_timer.start()
        self._hud_timer.start()
        self.setFocus()
        self.update()

    def set_aim_x(self, x: float) -> None:
        self._aim_x = self._clamp_aim(float(x))
        self.update()

    def move_aim(self, delta: float) -> None:
        self._aim_x = self._clamp_aim(self._aim_x + float(delta))
        self.update()

    def drop_current(self) -> bool:
        if self.results_visible or self.world.game_over:
            return False
        ball = self.world.drop(self._aim_x)
        if ball is None:
            return False
        self._sync_aim()
        self.update()
        return True

    def advance(self, dt: float) -> None:
        if self.results_visible:
            return
        if not self.world.game_over:
            self.world.step(dt)
        if self.world.game_over:
            self.finish_game()
        else:
            self.update()

    def finish_game(self) -> None:
        if self.results_visible:
            return
        self._save_records()
        self.results_visible = True
        self._tick_timer.stop()
        self._hud_timer.stop()
        self._set_result_buttons_visible(True)
        self._position_result_buttons()
        self.update()

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        if not self.results_visible and not self._tick_timer.isActive():
            self.restart_game()

    def resizeEvent(self, event):  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._sync_world_size()
        if hasattr(self, "_again_button"):
            self._position_result_buttons()
        if hasattr(self, "_window_close_button"):
            self._position_window_controls()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self._tick_timer.stop()
        self._hud_timer.stop()
        if not self._closed_signal_emitted:
            self._closed_signal_emitted = True
            self.finished.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802 - Qt override
        if event.key() == Qt.Key_Escape:
            self.finish_game()
            event.accept()
            return
        if self.results_visible:
            super().keyPressEvent(event)
            return
        if event.key() in (Qt.Key_Left, Qt.Key_A):
            self.move_aim(-KEY_AIM_STEP)
            event.accept()
            return
        if event.key() in (Qt.Key_Right, Qt.Key_D):
            self.move_aim(KEY_AIM_STEP)
            event.accept()
            return
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.drop_current()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent):  # noqa: N802 - Qt override
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        if self.results_visible:
            return
        pos = event.position().toPoint()
        field = self._field_rect()
        if pos.y() < FIELD_TOP:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        if field.contains(pos):
            self.set_aim_x(pos.x() - field.x())
            self.drop_current()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):  # noqa: N802 - Qt override
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        if not self.results_visible:
            pos = event.position().toPoint()
            if pos.y() >= FIELD_TOP:
                self.set_aim_x(pos.x() - self._field_rect().x())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        self._paint_card(painter)
        self._paint_hud(painter)
        self._paint_field(painter)
        if self.world.celebration_timer > 0 and not self.results_visible:
            self._paint_celebration(painter)
        if self.results_visible:
            self._paint_results(painter)

    def _on_tick(self) -> None:
        now = time.monotonic()
        if not self._last_tick:
            dt = 1.0 / 60.0
        else:
            dt = min(0.05, max(0.0, now - self._last_tick))
        self._last_tick = now
        self.advance(dt)

    def _field_rect(self) -> QRect:
        width = max(240, self.width() - FIELD_MARGIN_X * 2)
        height = max(300, self.height() - FIELD_TOP - FIELD_MARGIN_BOTTOM)
        return QRect(FIELD_MARGIN_X, FIELD_TOP, width, height)

    def _sync_world_size(self) -> None:
        field = self._field_rect()
        if abs(field.width() - self.world.width) > 0.5 or abs(field.height() - self.world.height) > 0.5:
            self.world.resize(field.width(), field.height())
        self._sync_aim()

    def _clamp_aim(self, x: float) -> float:
        radius = radius_for_level(self.world.next_level)
        return min(max(x, radius + 1.0), max(radius + 1.0, self.world.width - radius - 1.0))

    def _sync_aim(self) -> None:
        self._aim_x = self._clamp_aim(self._aim_x)

    def _paint_card(self, painter: QPainter) -> None:
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0), 18, 18)
        painter.setPen(QPen(QColor("#8F6346"), 1.6))
        painter.setBrush(QColor("#FFF4DA"))
        painter.drawPath(path)
        painter.setPen(QPen(QColor("#E0C39A"), 1.0))
        y = FIELD_TOP - 6
        painter.drawLine(FIELD_MARGIN_X, y, max(FIELD_MARGIN_X + 1, self.width() - FIELD_MARGIN_X), y)

    def _paint_hud(self, painter: QPainter) -> None:
        painter.setPen(QColor("#3B271C"))
        painter.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
        painter.drawText(20, 30, "合成大噜噜")

        painter.setFont(QFont("Microsoft YaHei UI", 12, QFont.DemiBold))
        painter.drawText(20, 58, f"分数 {self.world.score}")

        painter.setPen(QColor("#8A6243"))
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.drawText(126, 58, f"最高 {self.high_score}")

        combo = self.world.active_combo
        if combo >= 2:
            painter.setPen(QColor("#B85D35"))
            painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.DemiBold))
            painter.drawText(204, 58, f"连击 {combo} ×{self.world.combo_multiplier:.1f}")

        self._paint_next_preview(painter)

    def _paint_next_preview(self, painter: QPainter) -> None:
        center = QRectF(self.width() - 98.0, 14.0, 44.0, 44.0)
        painter.setPen(QPen(QColor("#B07A4F"), 1.4))
        painter.setBrush(QColor("#FFFBF2"))
        painter.drawEllipse(center)
        level = self.world.next_level
        pixmap = self._pixmap_for_level(level)
        if not pixmap.isNull():
            inner = center.adjusted(8, 8, -8, -8)
            clip = QPainterPath()
            clip.addEllipse(inner)
            painter.save()
            painter.setClipPath(clip)
            painter.drawPixmap(self._fit_rect(pixmap, inner), pixmap, QRectF(pixmap.rect()))
            painter.restore()
        painter.setPen(QColor("#8A6243"))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        label_rect = QRectF(self.width() - 156.0, 22.0, 54.0, 28.0)
        painter.drawText(label_rect, Qt.AlignRight | Qt.AlignVCenter, "下一只")

    def _paint_field(self, painter: QPainter) -> None:
        field = self._field_rect()
        path = QPainterPath()
        path.addRoundedRect(QRectF(field), 16, 16)
        painter.save()
        painter.setClipPath(path)
        painter.fillPath(path, QColor("#FFEFD2"))
        painter.fillRect(
            QRectF(field.left(), field.top(), field.width(), DANGER_LINE_Y),
            QColor(199, 62, 54, 16),
        )
        for ball in self.world.balls:
            self._paint_ball(painter, field, ball)
        for flash in self.world.flashes:
            progress = min(1.0, flash.age / FLASH_SECONDS)
            alpha = int(170 * (1.0 - progress))
            pen = QPen(QColor(199, 134, 82, alpha), 3.0 * (1.0 - progress) + 1.0)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            radius = flash.radius * (1.0 + 0.35 * progress)
            painter.drawEllipse(
                QRectF(field.left() + flash.x - radius, field.top() + flash.y - radius, radius * 2, radius * 2)
            )
        if not self.results_visible:
            self._paint_preview(painter, field)
        painter.restore()
        painter.setPen(QPen(QColor("#C9A176"), 1.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        self._paint_danger_line(painter, field, field.top() + DANGER_LINE_Y)

    def _paint_danger_line(self, painter: QPainter, field: QRect, line_y: int) -> None:
        alpha = 190
        width = 1.8
        if self.world.danger_time > 0:
            pulse = 0.5 + 0.5 * math.sin(self.world.time * 14.0)
            alpha = int(100 + 140 * pulse)
            width = 1.9 + 1.1 * pulse
        pen = QPen(QColor(199, 62, 54, alpha), width, Qt.DashLine)
        pen.setDashPattern([6.0, 5.0])
        painter.setPen(pen)
        painter.drawLine(field.left() + 10, line_y, field.right() - 10, line_y)
        if self.world.danger_time > 0 and not self.results_visible:
            remaining = max(0.0, DANGER_DURATION_SECONDS - self.world.danger_time)
            painter.setPen(QColor(199, 62, 54, 230))
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            painter.drawText(
                QRectF(field.right() - 118.0, line_y - 18.0, 108.0, 16.0),
                Qt.AlignRight | Qt.AlignVCenter,
                f"被压住啦 {remaining:.1f}s",
            )

    def _paint_preview(self, painter: QPainter, field: QRect) -> None:
        level = self.world.next_level
        radius = radius_for_level(level)
        cx = field.left() + min(max(self._aim_x, radius), max(radius, self.world.width - radius))
        cy = field.top() + radius + DROP_TOP_PADDING
        pen = QPen(QColor(143, 99, 70, 70), 1.2, Qt.DashLine)
        pen.setDashPattern([4.0, 4.0])
        painter.setPen(pen)
        painter.drawLine(int(cx), field.top() + 4, int(cx), max(field.top() + 4, int(cy - radius - 4)))
        painter.save()
        painter.setOpacity(0.45)
        rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        painter.setPen(QPen(QColor("#C78652"), 1.4, Qt.DashLine))
        painter.setBrush(QColor("#FFF8E8"))
        painter.drawEllipse(rect)
        pixmap = self._pixmap_for_level(level)
        if not pixmap.isNull():
            inner = rect.adjusted(radius * 0.16, radius * 0.16, -radius * 0.16, -radius * 0.16)
            clip = QPainterPath()
            clip.addEllipse(inner)
            painter.setClipPath(clip)
            painter.drawPixmap(self._fit_rect(pixmap, inner), pixmap, QRectF(pixmap.rect()))
        painter.restore()

    def _ball_wobble_scale(self, ball: MergeBall) -> tuple[float, float]:
        scale_x = 1.0
        scale_y = 1.0
        if ball.pop_age >= 0:
            progress = min(1.0, ball.pop_age / MERGE_POP_SECONDS)
            wave = math.sin(progress * math.pi * 3.0) * (1.0 - progress) ** 1.4
            scale_x += MERGE_WOBBLE_X * wave
            scale_y -= MERGE_WOBBLE_Y * wave
        if ball.squash_age >= 0:
            progress = min(1.0, ball.squash_age / IMPACT_SQUASH_SECONDS)
            wave = math.sin(progress * math.pi * 2.0) * (1.0 - progress) ** 1.6
            scale_x += IMPACT_SQUASH_X * wave
            scale_y -= IMPACT_SQUASH_Y * wave
        return scale_x, scale_y

    def _paint_ball(self, painter: QPainter, field: QRect, ball: MergeBall) -> None:
        radius = ball.radius
        scale_x, scale_y = self._ball_wobble_scale(ball)
        rx = radius * scale_x
        ry = radius * scale_y
        cx = field.left() + ball.x
        cy = field.top() + ball.y
        rect = QRectF(cx - rx, cy - ry, rx * 2, ry * 2)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(143, 99, 70, 36))
        painter.drawEllipse(rect.translated(0.0, 2.5))

        painter.setPen(QPen(QColor("#B07A4F"), 1.5))
        painter.setBrush(QColor("#FFF8E8"))
        painter.drawEllipse(rect)

        ring_color = TIER_RING_COLORS[max(1, min(TIER_COUNT, ball.level)) - 1]
        ring_width = 2.4 if ball.level >= 10 else 1.6
        painter.setPen(QPen(QColor(ring_color), ring_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(rect.adjusted(2.2, 2.2, -2.2, -2.2))

        pixmap = self._pixmap_for_level(ball.level)
        if not pixmap.isNull():
            inner = rect.adjusted(rx * 0.16, ry * 0.16, -rx * 0.16, -ry * 0.16)
            clip = QPainterPath()
            clip.addEllipse(inner)
            painter.save()
            painter.setClipPath(clip)
            painter.drawPixmap(self._fit_rect(pixmap, inner), pixmap, QRectF(pixmap.rect()))
            painter.restore()

        if ball.level == TIER_COUNT:
            badge = QRectF(cx - 23.0, cy + ry - 20.0, 46.0, 16.0)
            painter.setPen(QPen(QColor("#8F6346"), 1.0))
            painter.setBrush(QColor("#C78652"))
            painter.drawRoundedRect(badge, 8, 8)
            painter.setPen(QColor("#FFF8E8"))
            painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.DemiBold))
            painter.drawText(badge, Qt.AlignCenter, "500%")

    def _paint_celebration(self, painter: QPainter) -> None:
        field = self._field_rect()
        remaining = self.world.celebration_timer
        elapsed = CELEBRATION_SECONDS - remaining
        alpha = 1.0
        if elapsed < 0.2:
            alpha = elapsed / 0.2
        if remaining < 0.4:
            alpha = remaining / 0.4
        alpha = max(0.0, min(1.0, alpha))
        confetti_rng = random.Random(20261223)
        palette = ("#E8A05B", "#D88B47", "#C78652", "#F5D39B", "#9B5E38")
        painter.save()
        for _ in range(26):
            start_x = field.left() + confetti_rng.random() * field.width()
            fall_speed = 70.0 + confetti_rng.random() * 120.0
            drift = confetti_rng.uniform(-46.0, 46.0)
            color = palette[confetti_rng.randrange(len(palette))]
            radius = 2.4 + confetti_rng.random() * 2.2
            y = field.top() + ((elapsed * fall_speed + confetti_rng.random() * 80.0) % (field.height() + 40.0)) - 20.0
            x = start_x + drift * elapsed
            color_obj = QColor(color)
            color_obj.setAlpha(int(220 * alpha))
            painter.setPen(Qt.NoPen)
            painter.setBrush(color_obj)
            painter.drawEllipse(QRectF(x - radius, y - radius, radius * 2, radius * 2))
        banner = QRectF(field.left() + 30.0, field.top() + 118.0, field.width() - 60.0, 62.0)
        painter.setOpacity(alpha)
        painter.setPen(QPen(QColor("#B85D35"), 1.5))
        painter.setBrush(QColor("#FFF1C9"))
        painter.drawRoundedRect(banner, 12, 12)
        painter.setPen(QColor("#8F3F1E"))
        painter.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
        painter.drawText(
            QRectF(banner.left(), banner.top() + 8.0, banner.width(), 26.0),
            Qt.AlignCenter,
            "合出 500% 巨型噜噜！",
        )
        painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.DemiBold))
        painter.setPen(QColor("#B85D35"))
        painter.drawText(
            QRectF(banner.left(), banner.top() + 36.0, banner.width(), 18.0),
            Qt.AlignCenter,
            "首次达成 +200",
        )
        painter.restore()

    def _paint_results(self, painter: QPainter) -> None:
        painter.fillRect(self.rect(), QColor(20, 16, 12, 92))
        panel = self._result_panel_rect()
        painter.setPen(QPen(QColor("#8F6346"), 1.6))
        painter.setBrush(QColor("#FFF4DA"))
        painter.drawRoundedRect(panel, 14, 14)
        painter.setPen(QColor("#3B271C"))
        painter.setFont(QFont("Microsoft YaHei UI", 20, QFont.Bold))
        painter.drawText(panel.adjusted(0, 24, 0, 0), Qt.AlignHCenter | Qt.AlignTop, "合成大噜噜结算")
        painter.setFont(QFont("Microsoft YaHei UI", 13))
        lines = [
            f"本局分数：{self.world.score}",
            f"最高分：{self.high_score}",
            f"最高等级：Lv.{self.world.max_level}",
            f"最高连击：{self.world.best_combo} 连",
        ]
        if self.new_record:
            lines.append("新纪录！")
        painter.drawText(panel.adjusted(78, 80, -78, -96), Qt.AlignLeft | Qt.AlignTop, "\n".join(lines))

    def _result_panel_rect(self) -> QRect:
        panel = QRect(0, 0, 360, 310)
        panel.moveCenter(self.rect().center())
        return panel

    def _position_window_controls(self) -> None:
        button = self._window_close_button
        button.move(self.width() - button.width() - 10, 8)
        button.raise_()

    def _set_result_buttons_visible(self, visible: bool) -> None:
        self._again_button.setVisible(visible)
        self._close_button.setVisible(visible)

    def _position_result_buttons(self) -> None:
        panel = self._result_panel_rect()
        self._again_button.setGeometry(panel.left() + 44, panel.bottom() - 58, 122, 36)
        self._close_button.setGeometry(panel.right() - 166, panel.bottom() - 58, 122, 36)

    def _style_result_button(self, button: QPushButton, *, primary: bool) -> None:
        if primary:
            button.setStyleSheet(
                "QPushButton { background: #C78652; color: #FFF8E8; border: 1px solid #8F6346; "
                "border-radius: 8px; padding: 6px 16px; font-size: 13px; }"
                "QPushButton:hover { background: #A96B3F; }"
            )
        else:
            button.setStyleSheet(
                "QPushButton { background: #FFF8E8; color: #3B271C; border: 1px solid #8F6346; "
                "border-radius: 8px; padding: 6px 16px; font-size: 13px; }"
                "QPushButton:hover { background: #F5D39B; }"
            )

    def _pixmap_for_level(self, level: int) -> QPixmap:
        level = max(1, min(TIER_COUNT, int(level)))
        if level in self._pixmaps:
            return self._pixmaps[level]
        path = self._asset_dir / TIER_FILES[level - 1]
        pixmap = QPixmap()
        reader = QImageReader(str(path))
        size = reader.size()
        if size.isValid() and (size.width() > 220 or size.height() > 220):
            reader.setScaledSize(size.scaled(QSize(220, 220), Qt.KeepAspectRatio))
        if reader.canRead():
            image = reader.read()
            if not image.isNull():
                pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            fallback = QPixmap(str(path))
            if not fallback.isNull():
                pixmap = fallback
        self._pixmaps[level] = pixmap
        return pixmap

    @staticmethod
    def _fit_rect(pixmap: QPixmap, target: QRectF) -> QRectF:
        width, height = pixmap.width(), pixmap.height()
        if width <= 0 or height <= 0:
            return target
        scale = min(target.width() / width, target.height() / height)
        fit_width = width * scale
        fit_height = height * scale
        return QRectF(
            target.center().x() - fit_width / 2.0,
            target.center().y() - fit_height / 2.0,
            fit_width,
            fit_height,
        )

    def _load_records(self) -> None:
        try:
            if not self.record_path.exists():
                return
            data: Any = json.loads(self.record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return

        def positive_int(key: str) -> int:
            try:
                return max(0, int(data.get(key, 0)))
            except (TypeError, ValueError):
                return 0

        self.high_score = positive_int("high_score")
        self.best_level = min(TIER_COUNT, positive_int("best_level"))
        self.best_combo = positive_int("best_combo")
        self.games_played = positive_int("games")

    def _save_records(self) -> None:
        self.games_played += 1
        self.new_record = self.world.score > self.high_score
        if self.new_record:
            self.high_score = self.world.score
        if self.world.max_level > self.best_level:
            self.best_level = self.world.max_level
        if self.world.best_combo > self.best_combo:
            self.best_combo = self.world.best_combo
        payload = {
            "high_score": self.high_score,
            "best_level": self.best_level,
            "best_combo": self.best_combo,
            "games": self.games_played,
        }
        try:
            self.record_path.parent.mkdir(parents=True, exist_ok=True)
            self.record_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
