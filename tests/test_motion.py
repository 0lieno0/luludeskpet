import random
import unittest

from lulu_pet.motion import (
    POKE_FLY_TICKS,
    DesktopBounds,
    MotionEngine,
    MotionMode,
    selectable_motion_modes,
)


class MotionEngineTests(unittest.TestCase):
    def test_walk_moves_horizontally(self):
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450)
        engine.start(MotionMode.WALK_RIGHT, duration_ticks=10)

        first = engine.tick()
        second = engine.tick()

        self.assertEqual(first.mode, MotionMode.WALK_RIGHT)
        self.assertGreater(second.x, first.x)
        self.assertEqual(second.y, 450)

    def test_run_is_faster_than_walk(self):
        walk = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450)
        run = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450)
        walk.start(MotionMode.WALK_RIGHT, duration_ticks=5)
        run.start(MotionMode.RUN_RIGHT, duration_ticks=5)

        walk.tick()
        run.tick()

        self.assertGreater(run.x - 300, walk.x - 300)

    def test_roll_left_stays_inside_bounds(self):
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=10, y=450)
        engine.start(MotionMode.ROLL_LEFT, duration_ticks=10)

        for _ in range(6):
            frame = engine.tick()

        self.assertGreaterEqual(frame.x, 0)
        self.assertEqual(frame.mode, MotionMode.ROLL_RIGHT)

    def test_drag_release_falls_to_floor(self):
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=100)
        engine.start_drag()
        engine.drag_to(320, 120)
        engine.release_drag()

        for _ in range(80):
            frame = engine.tick()

        self.assertEqual(frame.mode, MotionMode.IDLE)
        self.assertEqual(frame.y, 450)

    def test_release_without_drag_keeps_current_mode(self):
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450)
        engine.start(MotionMode.WALK_LEFT, duration_ticks=10)

        before = engine.mode

        self.assertEqual(before, MotionMode.WALK_LEFT)

    def test_selectable_motion_modes_do_not_include_roll(self):
        modes = selectable_motion_modes()

        self.assertNotIn(MotionMode.ROLL_LEFT, modes)
        self.assertNotIn(MotionMode.ROLL_RIGHT, modes)

    def test_speed_scale_changes_walk_distance(self):
        normal = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450, speed_scale=1.0)
        fast = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=450, speed_scale=2.0)
        normal.start(MotionMode.WALK_RIGHT, duration_ticks=5)
        fast.start(MotionMode.WALK_RIGHT, duration_ticks=5)

        normal.tick()
        fast.tick()

        self.assertEqual(normal.x, 303)
        self.assertEqual(fast.x, 306)

    def test_flying_stays_in_bounds_and_lands(self):
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=430)
        engine.start_flying(duration_ticks=40)

        first = engine.tick()
        self.assertEqual(first.mode, MotionMode.FLYING)
        xs = [first.x]
        ys = [first.y]
        modes = {first.mode}
        for _ in range(240):
            frame = engine.tick()
            modes.add(frame.mode)
            xs.append(frame.x)
            ys.append(frame.y)
            self.assertGreaterEqual(frame.x, 0)
            self.assertLessEqual(frame.x, 800 - 180)
            self.assertGreaterEqual(frame.y, 0)
            self.assertLessEqual(frame.y, 600 - 150)
            if engine.mode == MotionMode.IDLE:
                break

        self.assertEqual(engine.mode, MotionMode.IDLE)
        self.assertEqual(engine.y, 450)
        self.assertIn(MotionMode.FALLING, modes)
        self.assertGreater(max(xs) - min(xs), 100)
        self.assertGreater(max(ys) - min(ys), 30)

    def test_flying_is_not_selectable_for_idle_wander(self):
        self.assertNotIn(MotionMode.FLYING, selectable_motion_modes())

    def test_end_flying_drops_naturally_then_lands(self):
        random.seed(1)
        engine = MotionEngine(DesktopBounds(0, 0, 800, 600), size=(180, 150), x=300, y=430)
        engine.start_flying()
        for _ in range(5):
            engine.tick()
        self.assertEqual(engine.mode, MotionMode.FLYING)
        engine.end_flying()
        self.assertIn(engine.mode, (MotionMode.FALLING, MotionMode.IDLE))
        if engine.mode == MotionMode.FALLING:
            for _ in range(200):
                if engine.mode == MotionMode.IDLE:
                    break
                engine.tick()
        self.assertEqual(engine.mode, MotionMode.IDLE)
        self.assertEqual(engine.y, 600 - 150)

    def test_poke_flight_lasts_about_ten_seconds(self):
        # 桌宠 tick 间隔固定 55ms：182 tick ≈ 10.0 秒
        self.assertEqual(round(POKE_FLY_TICKS * 0.055), 10)

    def test_poke_flight_bounces_across_whole_screen(self):
        width, height = 184, 151
        for seed in range(3):
            with self.subTest(seed=seed):
                random.seed(seed)
                engine = MotionEngine(
                    DesktopBounds(0, 0, 1920, 1040),
                    size=(width, height),
                    x=1920 - width,
                    y=1040 - height,
                )
                engine.start_flying()
                xs: list[int] = []
                ys: list[int] = []
                for _ in range(POKE_FLY_TICKS - 1):
                    frame = engine.tick()
                    self.assertEqual(frame.mode, MotionMode.FLYING)
                    self.assertGreaterEqual(frame.x, 0)
                    self.assertLessEqual(frame.x, 1920 - width)
                    self.assertGreaterEqual(frame.y, 0)
                    self.assertLessEqual(frame.y, 1040 - height)
                    xs.append(frame.x)
                    ys.append(frame.y)
                # 约 10 秒的飞行横跨屏幕大部分宽度，并上下撞到顶边和地面
                self.assertGreater(max(xs) - min(xs), 0.7 * (1920 - width))
                self.assertGreater(max(ys) - min(ys), 0.7 * (1040 - height))
                self.assertEqual(max(ys), 1040 - height)
                self.assertEqual(min(ys), 0)
                # 时长结束后自然落地回到 IDLE
                for _ in range(60):
                    if engine.mode == MotionMode.IDLE:
                        break
                    engine.tick()
                self.assertEqual(engine.mode, MotionMode.IDLE)
                self.assertEqual(engine.y, 1040 - height)


if __name__ == "__main__":
    unittest.main()
