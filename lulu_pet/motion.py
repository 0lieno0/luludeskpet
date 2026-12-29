from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import StrEnum


class MotionMode(StrEnum):
    IDLE = "idle"
    WALK_LEFT = "walk_left"
    WALK_RIGHT = "walk_right"
    RUN_LEFT = "run_left"
    RUN_RIGHT = "run_right"
    ROLL_LEFT = "roll_left"
    ROLL_RIGHT = "roll_right"
    SLEEP = "sleep"
    DRAGGED = "dragged"
    FALLING = "falling"
    FLYING = "flying"
    CHASING = "chasing"


POKE_FLY_SECONDS = 10.0
POKE_FLY_TICKS = 182  # 约 10 秒（桌宠 tick 间隔 55ms）；实际时长还由窗口按真实时间兜底
FLY_GRAVITY = 1.0
FLY_INITIAL_VX_RANGE = (22.0, 40.0)
FLY_INITIAL_VY_RANGE = (34.0, 56.0)
FLY_WALL_VX_RANGE = (20.0, 40.0)
FLY_FLOOR_VX_RANGE = (18.0, 42.0)
FLY_FLOOR_VY_RANGE = (34.0, 56.0)
FLY_TOP_KICK_RANGE = (2.0, 8.0)
# 空中每隔若干 tick 随机推一把，让弹跳覆盖全屏、不陷入固定轨迹。
FLY_RANDOM_KICK_INTERVAL = 45

CAT_TOY_SECONDS = 8.0
CAT_TOY_TICKS = 145  # 约 8 秒（桌宠 tick 间隔 55ms）；窗口按真实时间兜底
CAT_DOT_LEG_TICKS_RANGE = (16, 30)  # 红点每段随机折返约 0.9–1.6 秒
CAT_DOT_MARGIN_X = 60
CAT_DOT_MARGIN_TOP = 80
CAT_DOT_BOTTOM_RATIO = 0.68
CAT_CHASE_MAX_SPEED = 24.0  # 像素/tick，约 440 像素/秒
CAT_HOP_HEIGHT = 14.0
CAT_HOP_NEAR_HEIGHT = 28.0
CAT_HOP_FADE_TICKS = 10


def selectable_motion_modes() -> tuple[MotionMode, ...]:
    return (
        MotionMode.IDLE,
        MotionMode.IDLE,
        MotionMode.SLEEP,
        MotionMode.WALK_LEFT,
        MotionMode.WALK_RIGHT,
        MotionMode.RUN_LEFT,
        MotionMode.RUN_RIGHT,
    )


@dataclass(frozen=True)
class DesktopBounds:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height


@dataclass(frozen=True)
class MotionFrame:
    mode: MotionMode
    x: int
    y: int
    frame_index: int
    facing: int
    rotation_degrees: int = 0


class MotionEngine:
    def __init__(
        self,
        bounds: DesktopBounds,
        size: tuple[int, int],
        x: int | None = None,
        y: int | None = None,
        speed_scale: float = 1.0,
    ):
        self.bounds = bounds
        self.width, self.height = size
        self.speed_scale = max(0.4, min(2.2, speed_scale))
        self.x = self._clamp_x(bounds.right - self.width - 80 if x is None else x)
        self.floor_y = bounds.bottom - self.height
        self.y = self._clamp_y(self.floor_y if y is None else y)
        self.mode = MotionMode.IDLE
        self.facing = -1
        self.frame_index = 0
        self.ticks_left = 80
        self.velocity_y = 0.0
        self.velocity_x = 0.0
        self._fly_ticks = 0
        self.laser_x = float(self.x + self.width / 2)
        self.laser_y = float(self.bounds.top + self.bounds.height * 0.3)
        self._laser_from_x = self.laser_x
        self._laser_from_y = self.laser_y
        self._laser_to_x = self.laser_x
        self._laser_to_y = self.laser_y
        self._laser_leg_ticks = 0
        self._laser_leg_total = 1
        self._chase_ticks = 0
        self._chase_velocity_x = 0.0

    def start_flying(self, duration_ticks: int = POKE_FLY_TICKS) -> None:
        """被戳一戳：让桌宠在全屏范围内随机弹跳乱飞，结束后自然落回地面。"""
        self.mode = MotionMode.FLYING
        self.ticks_left = max(1, int(duration_ticks))
        self._fly_ticks = 0
        self.velocity_x = random.choice((-1, 1)) * random.uniform(*FLY_INITIAL_VX_RANGE)
        self.velocity_y = -random.uniform(*FLY_INITIAL_VY_RANGE)
        self.facing = -1 if self.velocity_x < 0 else 1

    def start_chasing(self, duration_ticks: int = CAT_TOY_TICKS) -> None:
        """逗噜棒：红点在全屏随机移动，桌宠贴着地面追光点并小跳，结束后落回待机。"""
        self.mode = MotionMode.CHASING
        self.ticks_left = max(1, int(duration_ticks))
        self._chase_ticks = 0
        self._chase_velocity_x = 0.0
        self.laser_x = random.uniform(*self._laser_x_range())
        self.laser_y = random.uniform(*self._laser_y_range())
        self._laser_from_x = self.laser_x
        self._laser_from_y = self.laser_y
        self._laser_to_x = self.laser_x
        self._laser_to_y = self.laser_y
        self._laser_leg_ticks = 1
        self._laser_leg_total = 1
        self.facing = 1 if self.laser_x >= self.x + self.width / 2 else -1

    def end_chasing(self) -> None:
        """立即结束逗噜棒追逐：红点消失，桌宠落地待机。"""
        if self.mode != MotionMode.CHASING:
            return
        self._chase_velocity_x = 0.0
        self.y = self.floor_y
        self.start(MotionMode.IDLE)

    def end_flying(self) -> None:
        """立即结束乱飞，转为自然下落（已在地面则直接回到待机）。"""
        if self.mode != MotionMode.FLYING:
            return
        self.velocity_x = 0.0
        if self.y >= self.floor_y:
            self.y = self.floor_y
            self.velocity_y = 0.0
            self.start(MotionMode.IDLE)
        else:
            self.start(MotionMode.FALLING, duration_ticks=9999)
            self.velocity_y = max(2.0, min(self.velocity_y, 10.0))

    def start(self, mode: MotionMode, duration_ticks: int | None = None) -> None:
        self.mode = mode
        self.ticks_left = duration_ticks if duration_ticks is not None else self._default_duration(mode)
        if mode in (MotionMode.WALK_LEFT, MotionMode.RUN_LEFT, MotionMode.ROLL_LEFT):
            self.facing = -1
        elif mode in (MotionMode.WALK_RIGHT, MotionMode.RUN_RIGHT, MotionMode.ROLL_RIGHT):
            self.facing = 1
        if mode == MotionMode.FALLING:
            self.velocity_y = max(self.velocity_y, 2.0)

    def start_drag(self) -> None:
        self.mode = MotionMode.DRAGGED
        self.ticks_left = 0
        self.velocity_y = 0.0

    def resize(self, width: int, height: int) -> None:
        """Apply a new window size while keeping the feet (bottom edge) anchored."""
        old_height = self.height
        self.width, self.height = int(width), int(height)
        self.floor_y = self.bounds.bottom - self.height
        self.x = self._clamp_x(self.x)
        self.y = self._clamp_y(self.y + (old_height - self.height))

    def drag_to(self, x: int, y: int) -> MotionFrame:
        self.x = self._clamp_x(x)
        self.y = self._clamp_y(y)
        return self._frame()

    def release_drag(self) -> None:
        if self.y < self.floor_y:
            self.start(MotionMode.FALLING, duration_ticks=9999)
        else:
            self.start(MotionMode.IDLE)

    def tick(self) -> MotionFrame:
        self.frame_index += 1

        if self.mode == MotionMode.DRAGGED:
            return self._frame()
        if self.mode == MotionMode.FLYING:
            self._fly()
            return self._frame()
        if self.mode == MotionMode.CHASING:
            self._chase()
            return self._frame()
        if self.mode == MotionMode.FALLING:
            self._fall()
            return self._frame()

        self._move_horizontal(self._speed_for(self.mode))
        self.ticks_left -= 1
        if self.ticks_left <= 0:
            self._choose_next_mode()
        return self._frame()

    def _move_horizontal(self, speed: int) -> None:
        if speed == 0:
            return
        self.x += speed * self.facing
        if self.x <= self.bounds.left:
            self.x = self.bounds.left
            self.start(self._opposite_mode(), self.ticks_left)
        elif self.x + self.width >= self.bounds.right:
            self.x = self.bounds.right - self.width
            self.start(self._opposite_mode(), self.ticks_left)

    def _fall(self) -> None:
        self.velocity_y = min(self.velocity_y + 1.4, 28)
        self.y = self._clamp_y(round(self.y + self.velocity_y))
        if self.y >= self.floor_y:
            self.y = self.floor_y
            self.velocity_y = 0.0
            self.start(MotionMode.IDLE)

    def _fly(self) -> None:
        """全屏随机弹跳：撞到任意一边都反弹并重新随机速度，空中也时不时随机加速/转向。"""
        vx = self.velocity_x
        vy = self.velocity_y + FLY_GRAVITY
        x = self.x + vx
        y = self.y + vy
        left = self.bounds.left
        right = self.bounds.right - self.width
        top = self.bounds.top
        floor = self.floor_y

        if x <= left or x >= right:
            x = left if x <= left else right
            away = 1 if x <= left else -1
            vx = away * random.uniform(*FLY_WALL_VX_RANGE)
            vy -= random.uniform(*FLY_TOP_KICK_RANGE)
        if y <= top:
            y = top
            vy = abs(vy) + random.uniform(2.0, 8.0)
            vx = random.choice((-1, 1)) * random.uniform(*FLY_WALL_VX_RANGE)
        elif y >= floor:
            y = floor
            # 落地不衰减：重新给一个足够大的向上速度，保证下一跳仍能跨越大半个屏幕。
            vy = -random.uniform(*FLY_FLOOR_VY_RANGE)
            vx = random.choice((-1, 1)) * random.uniform(*FLY_FLOOR_VX_RANGE)

        self._fly_ticks += 1
        if self._fly_ticks % FLY_RANDOM_KICK_INTERVAL == 0 and top < y < floor and left < x < right:
            # 空中随机推一把，避免轨迹过于规律。
            vx = random.choice((-1, 1)) * random.uniform(*FLY_FLOOR_VX_RANGE)
            vy -= random.uniform(6.0, 16.0)

        self.x = x
        self.y = y
        self.velocity_x = vx
        self.velocity_y = vy
        self.facing = -1 if vx < 0 else 1
        self.ticks_left -= 1
        if self.ticks_left <= 0:
            self.end_flying()

    def _laser_x_range(self) -> tuple[float, float]:
        left = self.bounds.left + CAT_DOT_MARGIN_X
        right = self.bounds.right - CAT_DOT_MARGIN_X
        if right <= left:
            center = self.bounds.left + self.bounds.width / 2.0
            return center, center
        return float(left), float(right)

    def _laser_y_range(self) -> tuple[float, float]:
        top = self.bounds.top + CAT_DOT_MARGIN_TOP
        bottom = self.bounds.top + max(CAT_DOT_MARGIN_TOP + 40, int(self.bounds.height * CAT_DOT_BOTTOM_RATIO))
        if bottom <= top:
            bottom = top + 40
        return float(top), float(bottom)

    def _pick_laser_waypoint(self) -> None:
        x_min, x_max = self._laser_x_range()
        y_min, y_max = self._laser_y_range()
        target_x = self.laser_x
        for _ in range(8):
            candidate_x = random.uniform(x_min, x_max)
            candidate_y = random.uniform(y_min, y_max)
            if abs(candidate_x - self.laser_x) >= min(140.0, (x_max - x_min) * 0.3):
                target_x = candidate_x
                target_y = candidate_y
                break
        else:
            target_x = x_min if self.laser_x >= (x_min + x_max) / 2 else x_max
            target_y = random.uniform(y_min, y_max)
        self._laser_from_x = self.laser_x
        self._laser_from_y = self.laser_y
        self._laser_to_x = target_x
        self._laser_to_y = target_y
        self._laser_leg_total = max(1, random.randint(*CAT_DOT_LEG_TICKS_RANGE))
        self._laser_leg_ticks = 0

    def _chase(self) -> None:
        """红点分段缓入缓出移动；桌宠在地面横向追红点的 x 位置，贴近时蹦得更高。"""
        if self._laser_leg_ticks >= self._laser_leg_total:
            self._pick_laser_waypoint()
        self._laser_leg_ticks += 1
        u = min(1.0, self._laser_leg_ticks / self._laser_leg_total)
        eased = 2 * u * u if u < 0.5 else 1 - ((-2 * u + 2) ** 2) / 2
        self.laser_x = self._laser_from_x + (self._laser_to_x - self._laser_from_x) * eased
        self.laser_y = self._laser_from_y + (self._laser_to_y - self._laser_from_y) * eased

        target_x = self.laser_x - self.width / 2.0
        dx = target_x - self.x
        max_speed = min(CAT_CHASE_MAX_SPEED, 10.0 + self._chase_ticks * 0.14) * self.speed_scale
        if abs(dx) > 6.0:
            desired_vx = math.copysign(min(max_speed, 3.0 + abs(dx) * 0.28), dx)
        else:
            desired_vx = 0.0
        self._chase_velocity_x += (desired_vx - self._chase_velocity_x) * 0.35
        self.x = self._clamp_x(round(self.x + self._chase_velocity_x))
        if abs(self._chase_velocity_x) > 0.5:
            self.facing = 1 if self._chase_velocity_x > 0 else -1

        near = abs(dx) <= self.width * 1.15
        hop_amp = CAT_HOP_NEAR_HEIGHT if near else CAT_HOP_HEIGHT
        fade = min(1.0, max(0, self.ticks_left) / CAT_HOP_FADE_TICKS)
        activity = min(1.0, 0.35 + abs(self._chase_velocity_x) / 12.0)
        hop = abs(math.sin(self._chase_ticks * 0.26 + 0.5)) * hop_amp * fade * activity
        ground_y = self.floor_y - hop
        if self.y < ground_y:
            # 从空中（例如打断戳飞）平滑降回地面，避免瞬移。
            self.y = min(ground_y, self.y + max(2.0, (ground_y - self.y) * 0.35))
        else:
            self.y = ground_y
        self.y = self._clamp_y(round(self.y))

        self._chase_ticks += 1
        self.ticks_left -= 1
        if self.ticks_left <= 0:
            self.end_chasing()

    def _choose_next_mode(self) -> None:
        self.start(random.choice(selectable_motion_modes()))

    def _opposite_mode(self) -> MotionMode:
        opposites = {
            MotionMode.WALK_LEFT: MotionMode.WALK_RIGHT,
            MotionMode.WALK_RIGHT: MotionMode.WALK_LEFT,
            MotionMode.RUN_LEFT: MotionMode.RUN_RIGHT,
            MotionMode.RUN_RIGHT: MotionMode.RUN_LEFT,
            MotionMode.ROLL_LEFT: MotionMode.ROLL_RIGHT,
            MotionMode.ROLL_RIGHT: MotionMode.ROLL_LEFT,
        }
        return opposites.get(self.mode, MotionMode.IDLE)

    def _frame(self) -> MotionFrame:
        rotation = 0
        if self.mode in (MotionMode.ROLL_LEFT, MotionMode.ROLL_RIGHT):
            rotation = (self.frame_index * 28 * self.facing) % 360
        return MotionFrame(self.mode, int(self.x), int(self.y), self.frame_index, self.facing, rotation)

    def _speed_for(self, mode: MotionMode) -> int:
        if mode in (MotionMode.WALK_LEFT, MotionMode.WALK_RIGHT):
            return max(1, round(3 * self.speed_scale))
        if mode in (MotionMode.RUN_LEFT, MotionMode.RUN_RIGHT):
            return max(1, round(8 * self.speed_scale))
        if mode in (MotionMode.ROLL_LEFT, MotionMode.ROLL_RIGHT):
            return max(1, round(6 * self.speed_scale))
        return 0

    def _default_duration(self, mode: MotionMode) -> int:
        if mode == MotionMode.IDLE:
            return random.randint(70, 140)
        if mode == MotionMode.SLEEP:
            return random.randint(120, 220)
        if mode in (MotionMode.RUN_LEFT, MotionMode.RUN_RIGHT):
            return random.randint(28, 60)
        if mode in (MotionMode.ROLL_LEFT, MotionMode.ROLL_RIGHT):
            return random.randint(45, 90)
        return random.randint(55, 120)

    def _clamp_x(self, value: int) -> int:
        return max(self.bounds.left, min(value, self.bounds.right - self.width))

    def _clamp_y(self, value: int) -> int:
        return max(self.bounds.top, min(value, self.floor_y))
