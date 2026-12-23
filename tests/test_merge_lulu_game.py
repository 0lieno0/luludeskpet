import json
import math
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPointingDevice
from PySide6.QtWidgets import QApplication

from lulu_pet.assets import AssetManager
from lulu_pet.controller import PetController
from lulu_pet.games.merge_lulu import (
    CELEBRATION_SECONDS,
    COMBO_MAX_MULTIPLIER,
    COMBO_WINDOW_SECONDS,
    DANGER_DURATION_SECONDS,
    DANGER_LINE_Y,
    FIELD_HEIGHT,
    FIELD_WIDTH,
    MERGE_LULU_WINDOW_SIZE,
    SPAWN_GRACE_SECONDS,
    TIER_COUNT,
    TIER_FILES,
    TIER_RADII,
    DROP_JITTER_VX,
    DROP_JITTER_X,
    MergeLuluWindow,
    MergeWorld,
    radius_for_level,
)
from lulu_pet.models import PetSettings
from lulu_pet.paths import resource_path
from lulu_pet.pet_window import PetWindow


def default_settings() -> PetSettings:
    return PetSettings(
        window_size=(220, 180),
        always_on_top=True,
        speech_interval_seconds=45,
        edge_snap=True,
        autostart=False,
        motion_speed_percent=100,
    )


class FakeBubble:
    def __init__(self):
        self.hidden = False

    def hide(self):
        self.hidden = True


class FakeSticker:
    def __init__(self):
        self.hidden = False

    def hide(self):
        self.hidden = True


def press_key(window: MergeLuluWindow, key: Qt.Key) -> None:
    event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
    window.keyPressEvent(event)


def mouse_button_event(window: MergeLuluWindow, kind, pos: QPointF, button, buttons) -> None:
    global_pos = QPointF(window.mapToGlobal(pos.toPoint()))
    event = QMouseEvent(
        kind,
        pos,
        pos,
        global_pos,
        button,
        buttons,
        Qt.NoModifier,
        QPointingDevice.primaryPointingDevice(),
    )
    if kind == QEvent.MouseButtonPress:
        window.mousePressEvent(event)
    elif kind == QEvent.MouseButtonRelease:
        window.mouseReleaseEvent(event)
    else:
        window.mouseMoveEvent(event)


def settle(world: MergeWorld, seconds: float, fps: int = 60) -> None:
    steps = int(round(seconds * fps))
    for _ in range(steps):
        world.step(1.0 / fps)


class MergeWorldConfigTests(unittest.TestCase):
    def test_tier_assets_and_radii_are_configured(self):
        self.assertEqual(TIER_COUNT, 11)
        self.assertEqual(len(TIER_FILES), TIER_COUNT)
        self.assertEqual(len(TIER_RADII), TIER_COUNT)
        self.assertEqual(len(set(TIER_FILES)), TIER_COUNT)
        self.assertTrue(all(b > a for a, b in zip(TIER_RADII, TIER_RADII[1:])))
        max_diameter = TIER_RADII[-1] * 2
        self.assertLessEqual(max_diameter, FIELD_WIDTH)
        for name in TIER_FILES:
            self.assertTrue(
                resource_path("assets", "lulu_transparent_gifs", name).exists(),
                f"missing tier asset: {name}",
            )

    def test_radius_for_level_clamps_out_of_range(self):
        self.assertEqual(radius_for_level(1), TIER_RADII[0])
        self.assertEqual(radius_for_level(0), TIER_RADII[0])
        self.assertEqual(radius_for_level(99), TIER_RADII[-1])
        self.assertEqual(radius_for_level(TIER_COUNT), TIER_RADII[-1])

    def test_reset_state_and_seed_reproducibility(self):
        first = MergeWorld(seed=7)
        second = MergeWorld(seed=7)
        self.assertEqual(first.score, 0)
        self.assertEqual(first.balls, [])
        self.assertEqual(first.best_combo, 0)
        self.assertFalse(first.game_over)
        self.assertIn(first.next_level, (1, 2, 3, 4))
        self.assertEqual(first.next_level, second.next_level)
        first.next_level = 4
        first.reset()
        self.assertEqual(first.next_level, second.next_level)
        self.assertEqual(first.balls, [])
        self.assertEqual(first.score, 0)

    def test_drop_respects_cooldown_and_clamps_inside_walls(self):
        world = MergeWorld(seed=3)
        first = world.drop(-50, level=1)
        self.assertIsNotNone(first)
        self.assertGreaterEqual(first.x, radius_for_level(1))
        self.assertLessEqual(first.x, radius_for_level(1) + 1.0)
        self.assertTrue(first.dropped)
        self.assertIsNone(world.drop(200, level=1))
        world.drop_cooldown = 0.0
        second = world.drop(9999, level=2)
        self.assertIsNotNone(second)
        self.assertLessEqual(second.x, world.width - radius_for_level(2))
        self.assertGreaterEqual(second.x, world.width - radius_for_level(2) - 1.0)
        self.assertIsNone(world.drop(100, level=1))
        world.drop_cooldown = 0.0
        world.game_over = True
        self.assertIsNone(world.drop(100, level=1))

    def test_drop_consumes_next_level_preview_only_for_default_drop(self):
        world = MergeWorld(seed=11)
        preview = world.next_level
        world.drop_cooldown = 0.0
        explicit = world.drop(100, level=3)
        self.assertEqual(explicit.level, 3)
        self.assertEqual(world.next_level, preview)
        world.drop_cooldown = 0.0
        spawned = world.drop(100)
        self.assertEqual(spawned.level, preview)
        next_preview = world.next_level
        self.assertIn(next_preview, (1, 2, 3, 4))
        world.drop_cooldown = 0.0
        again = world.drop(100)
        self.assertEqual(again.level, next_preview)

    def test_drop_distribution_matches_weights(self):
        world = MergeWorld(seed=3)
        counts = {level: 0 for level in (1, 2, 3, 4)}
        total = 4000
        for _ in range(total):
            counts[world._pick_level()] += 1
        for level, expected in ((1, 0.4), (2, 0.3), (3, 0.2), (4, 0.1)):
            self.assertAlmostEqual(counts[level] / total, expected, delta=0.04)

    def test_drop_cooldown_clears_after_enough_time(self):
        world = MergeWorld(seed=5)
        world.drop(100, level=1)
        settle(world, 0.61)
        self.assertEqual(world.drop_cooldown, 0.0)
        self.assertIsNotNone(world.drop(100, level=1))

    def test_drop_jitter_stays_near_target_and_is_bounded(self):
        world = MergeWorld(seed=9)
        target = world.width / 2
        world.drop_cooldown = 0.0
        ball = world.drop(target, level=1)
        self.assertLessEqual(abs(ball.x - target), DROP_JITTER_X)
        self.assertLessEqual(abs(ball.vx), DROP_JITTER_VX)


class MergePhysicsTests(unittest.TestCase):
    def test_dropped_ball_falls_to_floor_and_sleeps(self):
        world = MergeWorld(seed=1)
        ball = world.drop(FIELD_WIDTH / 2, level=1)
        settle(world, 4.0)
        self.assertAlmostEqual(ball.y, FIELD_HEIGHT - ball.radius, delta=1.5)
        self.assertTrue(ball.sleeping)
        self.assertLess(ball.speed, 1.0)
        self.assertFalse(world.game_over)

    def test_gravity_pulls_ball_down(self):
        world = MergeWorld(seed=1)
        ball = world.spawn_ball(100, 100, 2)
        world.step(1.0 / 60)
        self.assertGreater(ball.y, 100.0)
        self.assertGreater(ball.vy, 0.0)

    def test_side_wall_keeps_ball_inside(self):
        world = MergeWorld(seed=1)
        ball = world.spawn_ball(100, 120, 5, vx=-600)
        settle(world, 1.0)
        self.assertGreaterEqual(ball.x, ball.radius - 0.5)
        self.assertLessEqual(ball.x, world.width - ball.radius + 0.5)

    def test_dropped_ball_bounces_with_springy_restitution_and_squash(self):
        world = MergeWorld(seed=1)
        ball = world.drop(FIELD_WIDTH / 2, level=1)
        floor_y = world.height - ball.radius
        bounced = False
        peak_y = None
        saw_squash = False
        for _ in range(240):
            world.step(1.0 / 60)
            if ball.squash_age >= 0:
                saw_squash = True
            if not bounced:
                if ball.vy < 0 and ball.y < floor_y - 0.5:
                    bounced = True
                    peak_y = ball.y
            else:
                if ball.vy >= 0:
                    break
                peak_y = min(peak_y, ball.y)
        self.assertTrue(bounced)
        self.assertTrue(saw_squash)
        self.assertIsNotNone(peak_y)
        self.assertGreater(floor_y - peak_y, 45.0)

    def test_sleeping_balls_stay_still_without_jitter(self):
        world = MergeWorld(seed=1)
        ball = world.drop(150, level=3)
        settle(world, 4.0)
        self.assertTrue(ball.sleeping)
        before_x, before_y = ball.x, ball.y
        settle(world, 1.0)
        self.assertLess(abs(ball.x - before_x), 0.5)
        self.assertLess(abs(ball.y - before_y), 0.5)

    def test_supported_mixed_level_stack_settles_without_drift(self):
        world = MergeWorld(seed=1)
        y = world.height - radius_for_level(8)
        world.spawn_ball(150, y, 8, age=2.0)
        previous_level = 8
        for level in (5, 6, 4):
            y -= radius_for_level(previous_level) + radius_for_level(level)
            world.spawn_ball(150, y, level, age=2.0)
            previous_level = level
        settle(world, 1.5)
        self.assertTrue(all(ball.sleeping for ball in world.balls))
        self.assertEqual(max(ball.speed for ball in world.balls), 0.0)
        max_overlap = max(
            a.radius + b.radius - math.hypot(a.x - b.x, a.y - b.y)
            for i, a in enumerate(world.balls)
            for b in world.balls[i + 1 :]
        )
        self.assertLess(max_overlap, 0.5)
        self.assertFalse(world.game_over)

    def test_ball_on_curved_slope_slides_down_instead_of_sticking(self):
        world = MergeWorld(seed=1)
        big_radius = radius_for_level(8)
        small_radius = radius_for_level(2)
        base_x, base_y = 150.0, FIELD_HEIGHT - big_radius
        world.spawn_ball(base_x, base_y, 8, age=2.0)
        angle = math.radians(-55)
        ball = world.spawn_ball(
            base_x + (big_radius + small_radius) * math.cos(angle),
            base_y + (big_radius + small_radius) * math.sin(angle),
            2,
            dropped=True,
        )
        start_y = ball.y
        settle(world, 4.0)
        self.assertGreater(ball.y - start_y, 60.0)
        self.assertAlmostEqual(ball.y, FIELD_HEIGHT - small_radius, delta=1.5)

    def test_sleeping_ball_falls_after_support_is_removed(self):
        world = MergeWorld(seed=1)
        base_radius = radius_for_level(5)
        base = world.spawn_ball(200, FIELD_HEIGHT - base_radius, 5, age=2.0)
        top = world.spawn_ball(200, FIELD_HEIGHT - base_radius * 2 - 0.5, 2, age=2.0)
        settle(world, 2.0)
        self.assertTrue(top.sleeping)
        world.balls.remove(base)
        settle(world, 0.1)
        self.assertFalse(top.sleeping)
        settle(world, 2.0)
        self.assertAlmostEqual(top.y, FIELD_HEIGHT - top.radius, delta=1.5)

    def test_three_max_level_balls_trigger_danger_through_physics_steps(self):
        world = MergeWorld(seed=1)
        for index in range(3):
            world.spawn_ball(150, world.height - radius_for_level(11) - index * radius_for_level(11) * 2, 11, age=2.0)
        self.assertLess(min(ball.top for ball in world.balls), DANGER_LINE_Y)
        settle(world, 2.5)
        self.assertEqual(len(world.balls), 3)
        self.assertTrue(world.game_over)
        self.assertEqual(world.danger_time, DANGER_DURATION_SECONDS)

    def test_merge_creates_lock_pop_animation_and_flash(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(110, 300, 1)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 1)
        merged = world.balls[0]
        self.assertEqual(merged.level, 2)
        self.assertGreater(merged.merge_lock, 0.0)
        self.assertGreaterEqual(merged.pop_age, 0.0)
        self.assertEqual(len(world.flashes), 1)
        settle(world, 0.5)
        self.assertEqual(merged.pop_age, -1.0)
        self.assertEqual(world.flashes, [])

    def test_merged_ball_touching_same_level_at_bottom_keeps_merging(self):
        world = MergeWorld(seed=1)
        radius4 = radius_for_level(4)
        world.spawn_ball(120, world.height - radius4, 4, age=2.0)
        settle(world, 0.5)
        # 底部两只 Lv.3 合成 Lv.4 后紧挨着已有的 Lv.4，锁定结束后应继续合成 Lv.5。
        world.spawn_ball(178, world.height - 40, 3, age=2.0)
        world.spawn_ball(184, world.height - 40, 3, age=2.0)
        settle(world, 1.0)
        self.assertEqual(len(world.balls), 1)
        self.assertEqual(world.balls[0].level, 5)

    def test_touching_equal_level_balls_merge_within_contact_tolerance(self):
        world = MergeWorld(seed=1)
        radius = radius_for_level(2)
        world.spawn_ball(100, 300, 2)
        world.spawn_ball(100 + radius * 2 + 0.4, 300, 2)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 1)
        self.assertEqual(world.balls[0].level, 3)

        separated = MergeWorld(seed=1)
        separated.spawn_ball(100, 300, 2)
        separated.spawn_ball(100 + radius * 2 + 2.0, 300, 2)
        separated.step(1.0 / 60)
        self.assertEqual(len(separated.balls), 2)


class MergeScoringTests(unittest.TestCase):
    def test_same_level_overlap_merges_and_scores(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(110, 300, 1)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 1)
        merged = world.balls[0]
        self.assertEqual(merged.level, 2)
        self.assertAlmostEqual(merged.x, 105.0, delta=3.0)
        self.assertEqual(world.score, 10)
        self.assertEqual(world.max_level, 2)
        self.assertEqual(world.combo_count, 1)
        self.assertEqual(world.best_combo, 1)

    def test_different_levels_do_not_merge(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(110, 300, 2)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 2)
        self.assertEqual(world.score, 0)
        self.assertEqual(world.max_level, 1)

    def test_max_level_balls_do_not_merge_further(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(150, 300, TIER_COUNT)
        world.spawn_ball(160, 300, TIER_COUNT)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 2)
        self.assertEqual(world.score, 0)
        self.assertFalse(world.reached_max)
        self.assertEqual(world.max_level, 1)

    def test_first_level_11_merge_awards_bonus_once(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 10)
        world.spawn_ball(110, 300, 10)
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 1)
        self.assertEqual(world.balls[0].level, TIER_COUNT)
        self.assertTrue(world.reached_max)
        self.assertEqual(world.max_level, TIER_COUNT)
        self.assertEqual(world.score, 100 + 200)
        self.assertGreater(world.celebration_timer, 0.0)

        world.balls = []
        world.spawn_ball(100, 300, 10)
        world.spawn_ball(110, 300, 10)
        before = world.score
        world.step(1.0 / 60)
        self.assertEqual(len(world.balls), 1)
        self.assertEqual(world.balls[0].level, TIER_COUNT)
        self.assertAlmostEqual(world.score - before, 110.0, delta=4.0)
        self.assertTrue(world.reached_max)

    def test_celebration_timer_decays(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 10)
        world.spawn_ball(110, 300, 10)
        world.step(1.0 / 60)
        self.assertGreater(world.celebration_timer, 0.0)
        settle(world, CELEBRATION_SECONDS + 0.2)
        self.assertEqual(world.celebration_timer, 0.0)

    def test_combo_chain_multiplies_score_within_window(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(60, 300, 1)
        world.spawn_ball(70, 300, 1)
        world.spawn_ball(280, 300, 3)
        world.spawn_ball(290, 300, 3)
        world.step(1.0 / 60)
        self.assertEqual(world.score, 43)
        self.assertEqual(world.combo_count, 2)
        self.assertEqual(world.best_combo, 2)
        self.assertEqual(len(world.balls), 2)

    def test_combo_multiplier_caps_at_two_and_best_combo_tracks_chain(self):
        world = MergeWorld(seed=1)
        world.combo_count = 10
        world._last_merge_time = world.time
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(105, 300, 1)
        world.step(1.0 / 60)
        self.assertEqual(world.score, 20)
        self.assertEqual(world.best_combo, 11)
        self.assertEqual(
            min(1.0 + 0.1 * (world.combo_count - 1), COMBO_MAX_MULTIPLIER),
            COMBO_MAX_MULTIPLIER,
        )

        world.balls = []
        world._last_merge_time = world.time
        before = world.score
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(105, 300, 1)
        world.step(1.0 / 60)
        self.assertEqual(world.score - before, 20)
        self.assertEqual(world.combo_count, 12)
        self.assertEqual(world.best_combo, 12)

    def test_combo_resets_after_window(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 300, 1)
        world.spawn_ball(110, 300, 1)
        world.step(1.0 / 60)
        self.assertEqual(world.score, 10)
        self.assertEqual(world.active_combo, 1)
        settle(world, COMBO_WINDOW_SECONDS + 0.6)
        self.assertEqual(world.active_combo, 0)
        self.assertEqual(world.combo_multiplier, 1.0)

        world.balls = []
        world.spawn_ball(100, 400, 1)
        world.spawn_ball(110, 400, 1)
        world.step(1.0 / 60)
        self.assertEqual(world.combo_count, 1)
        self.assertEqual(world.score, 20)
        self.assertEqual(world.best_combo, 1)


class MergeDangerTests(unittest.TestCase):
    def test_grace_period_blocks_danger_accumulation(self):
        world = MergeWorld(seed=1)
        ball = world.spawn_ball(100, 30, 2)
        self.assertLess(ball.top, DANGER_LINE_Y)
        world._update_danger(0.5)
        self.assertEqual(world.danger_time, 0.0)
        self.assertFalse(world.game_over)
        ball.age = SPAWN_GRACE_SECONDS + 0.1
        world._update_danger(0.5)
        self.assertAlmostEqual(world.danger_time, 0.5, places=5)
        self.assertFalse(world.game_over)

    def test_continuous_danger_for_duration_finishes_game(self):
        world = MergeWorld(seed=1)
        ball = world.spawn_ball(100, 30, 2, age=2.0)
        self.assertLess(ball.top, DANGER_LINE_Y)
        world._update_danger(1.0)
        self.assertFalse(world.game_over)
        world._update_danger(0.49)
        self.assertFalse(world.game_over)
        self.assertAlmostEqual(world.danger_time, 1.49, places=5)
        world._update_danger(0.02)
        self.assertTrue(world.game_over)
        self.assertEqual(world.danger_time, DANGER_DURATION_SECONDS)

    def test_moving_ball_above_line_is_not_danger(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(100, 30, 2, age=2.0, vy=-220)
        world._update_danger(1.0)
        self.assertEqual(world.danger_time, 0.0)
        self.assertFalse(world.game_over)

    def test_ball_dropping_below_line_resets_warning_timer(self):
        world = MergeWorld(seed=1)
        ball = world.spawn_ball(100, 30, 2, age=2.0)
        world._update_danger(0.9)
        self.assertAlmostEqual(world.danger_time, 0.9, places=5)
        ball.y = 220
        world._update_danger(0.2)
        self.assertEqual(world.danger_time, 0.0)
        ball.y = 30
        world._update_danger(1.0)
        self.assertFalse(world.game_over)
        world._update_danger(0.6)
        self.assertTrue(world.game_over)

    def test_falling_ball_never_triggers_danger(self):
        world = MergeWorld(seed=1)
        world.spawn_ball(196, 20, 1, dropped=True)
        settle(world, 3.0)
        self.assertFalse(world.game_over)
        self.assertEqual(world.danger_time, 0.0)


class MergeLuluWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, tmp: str, **kwargs) -> MergeLuluWindow:
        window = MergeLuluWindow(
            record_path=Path(tmp) / "merge_lulu_records.json",
            seed=kwargs.pop("seed", 5),
            **kwargs,
        )
        return window

    def restart_manual(self, window: MergeLuluWindow) -> None:
        window.restart_game()
        window._tick_timer.stop()
        window._hud_timer.stop()

    def test_window_size_flags_and_restart_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.assertEqual((window.width(), window.height()), MERGE_LULU_WINDOW_SIZE)
                self.assertTrue(window.windowFlags() & Qt.FramelessWindowHint)
                self.assertFalse(window.windowFlags() & Qt.WindowStaysOnTopHint)
                self.assertEqual(window.windowType(), Qt.Window)
                self.restart_manual(window)
                self.assertFalse(window.results_visible)
                self.assertEqual(window.world.score, 0)
                self.assertEqual(window.world.balls, [])
                self.assertIn(window.world.next_level, (1, 2, 3, 4))
                self.assertTrue(window._again_button.isHidden())
                self.assertTrue(window._close_button.isHidden())
            finally:
                window.close()

    def test_keyboard_moves_aim_drops_with_cooldown_and_escape_finishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.restart_manual(window)
                center = window.world.width / 2.0
                self.assertAlmostEqual(window._aim_x, center, places=5)
                press_key(window, Qt.Key_Right)
                self.assertAlmostEqual(window._aim_x, center + 22.0, places=5)
                press_key(window, Qt.Key_A)
                self.assertAlmostEqual(window._aim_x, center, places=5)

                press_key(window, Qt.Key_Space)
                self.assertEqual(len(window.world.balls), 1)
                self.assertAlmostEqual(window.world.balls[0].x, center, delta=2.0)
                press_key(window, Qt.Key_Space)
                self.assertEqual(len(window.world.balls), 1)

                for _ in range(45):
                    window.advance(1.0 / 60)
                press_key(window, Qt.Key_Space)
                self.assertEqual(len(window.world.balls), 2)

                press_key(window, Qt.Key_Escape)
                self.assertTrue(window.results_visible)
                self.assertFalse(window._again_button.isHidden())
                self.assertFalse(window._close_button.isHidden())
            finally:
                window.close()

    def test_mouse_header_drag_and_field_click_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.restart_manual(window)
                header = QPointF(120.0, 20.0)
                mouse_button_event(window, QEvent.MouseButtonPress, header, Qt.LeftButton, Qt.LeftButton)
                self.assertIsNotNone(window._drag_offset)
                self.assertEqual(len(window.world.balls), 0)
                mouse_button_event(window, QEvent.MouseButtonRelease, header, Qt.LeftButton, Qt.NoButton)
                self.assertIsNone(window._drag_offset)

                field = window._field_rect()
                click = QPointF(field.x() + 100.0, field.y() + 120.0)
                mouse_button_event(window, QEvent.MouseButtonPress, click, Qt.LeftButton, Qt.LeftButton)
                self.assertEqual(len(window.world.balls), 1)
                self.assertAlmostEqual(window.world.balls[0].x, 100.0, delta=2.0)
            finally:
                window.close()

    def test_aim_is_clamped_for_large_next_ball(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.restart_manual(window)
                window.world.next_level = 4
                window.set_aim_x(-500.0)
                radius = radius_for_level(4)
                self.assertAlmostEqual(window._aim_x, radius + 1.0, places=5)
                window.set_aim_x(9999.0)
                self.assertAlmostEqual(window._aim_x, window.world.width - radius - 1.0, places=5)
            finally:
                window.close()

    def test_finish_game_saves_records_and_emits_finished_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            finished: list[bool] = []
            window.finished.connect(lambda: finished.append(True))
            try:
                self.restart_manual(window)
                window.world.score = 420
                window.world.max_level = 6
                window.world.best_combo = 3
                window.world.game_over = True
                window.advance(1.0 / 60)
                self.assertTrue(window.results_visible)
                self.assertTrue(window.new_record)
                self.assertEqual(window.high_score, 420)
                self.assertFalse(window._again_button.isHidden())
                saved = json.loads(window.record_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["high_score"], 420)
                self.assertEqual(saved["best_level"], 6)
                self.assertEqual(saved["best_combo"], 3)
                self.assertEqual(saved["games"], 1)
                window.close()
                self.assertEqual(finished, [True])
            finally:
                window.close()

    def test_records_keep_higher_score_and_load_existing_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = Path(tmp) / "merge_lulu_records.json"
            first = self.make_window(tmp)
            try:
                self.restart_manual(first)
                first.world.score = 128
                first.world.max_level = 5
                first.world.best_combo = 4
                first.finish_game()
            finally:
                first.close()

            second = self.make_window(tmp)
            try:
                self.assertEqual(second.high_score, 128)
                self.assertEqual(second.best_level, 5)
                self.assertEqual(second.best_combo, 4)
                self.assertEqual(second.games_played, 1)
                self.restart_manual(second)
                second.world.score = 64
                second.world.max_level = 3
                second.world.best_combo = 2
                second.finish_game()
                self.assertFalse(second.new_record)
                self.assertEqual(second.high_score, 128)
                self.assertEqual(second.best_level, 5)
                self.assertEqual(second.best_combo, 4)
                saved = json.loads(record_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["games"], 2)
                self.assertEqual(saved["high_score"], 128)
            finally:
                second.close()

    def test_invalid_record_file_loads_as_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = Path(tmp) / "merge_lulu_records.json"
            record_path.write_text("{bad json", encoding="utf-8")
            window = self.make_window(tmp)
            try:
                self.assertEqual(window.high_score, 0)
                self.assertEqual(window.best_level, 0)
                self.assertEqual(window.best_combo, 0)
                self.assertEqual(window.games_played, 0)
            finally:
                window.close()

    def test_restart_after_results_clears_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.restart_manual(window)
                window.world.score = 50
                window.world.game_over = True
                window.advance(1.0 / 60)
                self.assertTrue(window.results_visible)
                self.restart_manual(window)
                self.assertFalse(window.results_visible)
                self.assertFalse(window.new_record)
                self.assertEqual(window.world.score, 0)
                self.assertEqual(window.world.balls, [])
                self.assertTrue(window._again_button.isHidden())
            finally:
                window.close()

    def test_window_close_button_is_visible_and_closes_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            finished: list[bool] = []
            window.finished.connect(lambda: finished.append(True))
            try:
                self.restart_manual(window)
                window.show()
                self.app.processEvents()
                button = window._window_close_button
                self.assertFalse(button.isHidden())
                self.assertEqual(button.toolTip(), "关闭游戏")
                geometry = button.geometry()
                self.assertLessEqual(geometry.right(), window.width())
                self.assertGreaterEqual(geometry.left(), window.width() - 48)
                self.assertLessEqual(geometry.top(), 16)
                button.click()
                self.app.processEvents()
                self.assertFalse(window.isVisible())
                self.assertFalse(window.results_visible)
                self.assertEqual(finished, [True])
            finally:
                window.close()

    def test_merge_pop_and_impact_wobble_squash_and_stretch(self):
        from lulu_pet.games.merge_lulu import IMPACT_SQUASH_SECONDS, MERGE_POP_SECONDS, MergeBall

        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                popping = MergeBall(x=100, y=100, level=4, pop_age=0.06)
                sx, sy = window._ball_wobble_scale(popping)
                self.assertGreater(sx, 1.05)
                self.assertLess(sy, 0.95)

                squashing = MergeBall(x=100, y=100, level=4, squash_age=IMPACT_SQUASH_SECONDS * 0.15)
                sx, sy = window._ball_wobble_scale(squashing)
                self.assertGreater(sx, 1.03)
                self.assertLess(sy, 0.96)

                settled = MergeBall(x=100, y=100, level=4)
                self.assertEqual(window._ball_wobble_scale(settled), (1.0, 1.0))
                self.assertGreater(MERGE_POP_SECONDS, 0.25)
            finally:
                window.close()

    def test_paint_states_render_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = self.make_window(tmp)
            try:
                self.restart_manual(window)
                window.world.balls = []
                for level in range(1, TIER_COUNT + 1):
                    window.world.spawn_ball(30 + (level - 1) * 32, 160 + (level % 3) * 90, level)
                window.world.score = 123
                window.world.danger_time = 0.6
                window.world.celebration_timer = 1.6
                preview = window.grab()
                self.assertFalse(preview.isNull())
                window.finish_game()
                results = window.grab()
                self.assertFalse(results.isNull())
            finally:
                window.close()


class MergeLuluPetIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pet_window_restores_visibility_and_motion_after_merge_game(self):
        pet = PetWindow(PetController(AssetManager(None)), default_settings())
        pet._bubble = FakeBubble()
        pet._sticker = FakeSticker()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                pet.show()
                pet.set_motion_paused(False)

                pet.start_merge_lulu_game()

                self.assertFalse(pet.isVisible())
                self.assertTrue(pet.motion_paused)
                self.assertTrue(pet._bubble.hidden)
                self.assertTrue(pet._sticker.hidden)
                game = pet._active_game_window
                self.assertIsInstance(game, MergeLuluWindow)
                self.assertFalse(game.isFullScreen())
                self.assertLessEqual(game.width(), MERGE_LULU_WINDOW_SIZE[0])
                self.assertLessEqual(game.height(), MERGE_LULU_WINDOW_SIZE[1])
                screen = pet.screen() or self.app.primaryScreen()
                available = screen.availableGeometry()
                self.assertLessEqual(abs(game.geometry().center().x() - available.center().x()), 2)
                self.assertLessEqual(abs(game.geometry().center().y() - available.center().y()), 2)

                game.record_path = Path(tmp) / "merge_lulu_records.json"
                game.finish_game()
                game.close()
                QApplication.processEvents()

                self.assertTrue(pet.isVisible())
                self.assertFalse(pet.motion_paused)
                self.assertIsNone(pet._active_game_window)
            finally:
                if pet._active_game_window:
                    pet._active_game_window.close()
                pet.close()


if __name__ == "__main__":
    unittest.main()
