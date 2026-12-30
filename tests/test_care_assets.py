import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from lulu_pet.care import FOODS
from lulu_pet.care_assets import (
    ACTION_DURATION_MS,
    ANIMATION_FPS,
    CANVAS_SIZE,
    CARE_ACTIONS,
    FRAME_COUNT,
    FRAME_INTERVAL_MS,
    LOOP_ACTIONS,
    action_available,
    action_frame_paths,
    action_preview_path,
    bubble_frame_paths,
    food_action,
    icon_path,
    idle_gif_path,
    load_icon,
    load_sequence,
)


class CareAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_playback_convention_constants(self):
        self.assertEqual(ANIMATION_FPS, 20)
        self.assertEqual(FRAME_INTERVAL_MS, 50)
        self.assertEqual(FRAME_COUNT, 40)
        self.assertEqual(ACTION_DURATION_MS, 2000)
        self.assertEqual(CANVAS_SIZE, 256)
        self.assertEqual(LOOP_ACTIONS, frozenset({"sleep"}))

    def test_every_action_has_40_frames_and_preview(self):
        self.assertEqual(len(CARE_ACTIONS), 12)
        for action in CARE_ACTIONS:
            with self.subTest(action=action):
                self.assertTrue(action_available(action))
                self.assertEqual(len(action_frame_paths(action)), 40)
                for path in action_frame_paths(action):
                    self.assertTrue(path.is_file(), path)
                self.assertTrue(action_preview_path(action).is_file())

    def test_idle_gif_and_icon_assets_exist(self):
        self.assertTrue(idle_gif_path().is_file())
        names = [
            "status_hunger",
            "status_clean",
            "status_mood",
            "status_energy",
            "status_bond",
            "badge_dirty",
            "badge_hungry",
            "badge_sleepy",
            "badge_sad",
            "badge_happy",
            "badge_clean",
            "care_feed",
            "care_bath",
            "care_wipe",
            "care_play",
            "care_sleep",
            "care_status",
            "level_1",
            "level_2",
            "level_3",
            "level_4",
            "level_5",
            "particle_heart",
            "particle_star",
            "particle_confetti",
            "particle_note",
            "particle_orange",
            "particle_dust",
            "action_celebrate",
        ]
        for name in names + [f"food_{food.id}" for food in FOODS]:
            with self.subTest(icon=name):
                self.assertTrue(icon_path(name).is_file(), name)
        self.assertEqual(len(bubble_frame_paths()), 6)
        for path in bubble_frame_paths():
            self.assertTrue(path.is_file(), path)

    def test_food_action_mapping_matches_existing_sequences(self):
        self.assertEqual(len(FOODS), 6)
        for food in FOODS:
            with self.subTest(food=food.id):
                action = food_action(food.id)
                self.assertEqual(action, food.action)
                self.assertTrue(action_available(action))
        self.assertEqual(food_action("missing"), "")

    def test_load_sequence_and_icons(self):
        frames = load_sequence("celebrate")
        self.assertEqual(len(frames), 40)
        self.assertFalse(frames[0].isNull())
        self.assertEqual((frames[0].width(), frames[0].height()), (256, 256))
        self.assertEqual(load_sequence("missing"), ())

        badge = load_icon("badge_hungry", 30)
        self.assertFalse(badge.isNull())
        self.assertEqual((badge.width(), badge.height()), (30, 30))
        self.assertTrue(load_icon("badge_missing", 30).isNull())


if __name__ == "__main__":
    unittest.main()
