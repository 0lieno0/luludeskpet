import tempfile
import unittest
from pathlib import Path

from lulu_pet.care import (
    DEFAULT_STATS,
    FOOD_BY_ID,
    FRESH_SECONDS,
    OFFLINE_DECAY_CAP_SECONDS,
    CareEngine,
    CareState,
    CareStore,
    level_for_bond,
)


class CareEngineTests(unittest.TestCase):
    def test_fresh_engine_defaults_and_badge(self):
        engine = CareEngine(CareState.fresh(now=1000.0))

        self.assertEqual(
            engine.snapshot(),
            {k: int(v) for k, v in DEFAULT_STATS.items()},
        )
        self.assertEqual(engine.level_info(), (1, "初识"))
        self.assertEqual(engine.badge(now=1000.0), "happy")

    def test_hourly_decay_and_offline_cap(self):
        engine = CareEngine(CareState.fresh(now=1000.0))

        changed = engine.tick(now=1000.0 + 3600.0)

        self.assertTrue(changed)
        self.assertAlmostEqual(engine.state.hunger, 75.0, places=3)
        self.assertAlmostEqual(engine.state.clean, 82.0, places=3)
        self.assertAlmostEqual(engine.state.mood, 80.0, places=3)
        self.assertAlmostEqual(engine.state.energy, 87.5, places=3)

        capped = CareEngine(CareState.fresh(now=1000.0))
        capped.tick(now=1000.0 + OFFLINE_DECAY_CAP_SECONDS + 48 * 3600.0)
        self.assertAlmostEqual(capped.state.hunger, 20.0, places=3)

    def test_tick_ignores_sub_second_calls(self):
        engine = CareEngine(CareState.fresh(now=1000.0))

        self.assertFalse(engine.tick(now=1000.4))
        self.assertEqual(engine.state.last_updated, 1000.0)

    def test_low_hunger_and_clean_add_mood_penalty(self):
        state = CareState(hunger=20.0, clean=20.0, mood=60.0, energy=80.0, bond=0.0, last_updated=1000.0)
        engine = CareEngine(state)

        engine.tick(now=1000.0 + 3600.0)

        # 基础 -2，另因饱食/清洁过低各 -2，共 -6。
        self.assertAlmostEqual(engine.state.mood, 54.0, places=3)

    def test_fresh_bath_halves_clean_decay(self):
        state = CareState(clean=100.0, last_updated=1000.0, fresh_until=1000.0 + FRESH_SECONDS)
        engine = CareEngine(state)

        engine.tick(now=1000.0 + 300.0)

        self.assertAlmostEqual(engine.state.clean, 100.0 - 3.0 * 0.5 * (300.0 / 3600.0), places=3)

    def test_sleep_recovers_energy_and_slows_decay(self):
        state = CareState(energy=40.0, last_updated=1000.0)
        engine = CareEngine(state)

        engine.tick(now=1010.0, sleeping=True)

        self.assertAlmostEqual(engine.state.energy, 50.0, places=3)
        self.assertLess(engine.state.hunger, 80.0)

    def test_feed_applies_food_effects_and_cooldown(self):
        engine = CareEngine(CareState(hunger=40.0, clean=80.0, mood=70.0, energy=80.0, bond=0.0, last_updated=1000.0))

        outcome = engine.act("feed", "fish", now=1000.0)

        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.animation, "eat_fish")
        self.assertEqual(outcome.food_id, "fish")
        self.assertIn("小鱼干", outcome.message)
        self.assertAlmostEqual(engine.state.hunger, 70.0, places=3)
        self.assertAlmostEqual(engine.state.mood, 75.0, places=3)
        self.assertAlmostEqual(engine.state.bond, 1.0, places=3)

        blocked = engine.act("feed", "fish", now=1005.0)
        self.assertFalse(blocked.ok)
        self.assertIn("冷却", blocked.reason)

        again = engine.act("feed", "fish", now=1021.0)
        self.assertTrue(again.ok)
        self.assertAlmostEqual(engine.state.hunger, 70.0 - 5.0 * 21.0 / 3600.0 + 30.0, places=3)

    def test_food_table_covers_all_six_foods(self):
        self.assertEqual(len(FOOD_BY_ID), 6)
        for food in FOOD_BY_ID.values():
            self.assertTrue(food.summary.startswith("饱食+"))

    def test_unknown_food_or_action_fails(self):
        engine = CareEngine(CareState.fresh(now=1000.0))

        self.assertFalse(engine.act("feed", "unknown", now=1000.0).ok)
        self.assertFalse(engine.act("dance", now=1000.0).ok)

    def test_bath_sets_clean_fresh_and_cooldown(self):
        engine = CareEngine(CareState(clean=40.0, mood=50.0, bond=0.0, last_updated=1000.0))

        outcome = engine.act("bath", now=1000.0)

        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.animation, "bath")
        self.assertEqual(engine.state.clean, 100.0)
        self.assertEqual(engine.state.mood, 55.0)
        self.assertEqual(engine.state.bond, 3.0)
        self.assertEqual(engine.state.fresh_until, 1000.0 + FRESH_SECONDS)
        self.assertFalse(engine.act("bath", now=1100.0).ok)
        self.assertEqual(engine.badge(now=1000.0), "clean")
        engine.state.mood = 85.0
        self.assertEqual(engine.badge(now=1000.0), "happy")

    def test_play_spends_energy_and_clamps(self):
        engine = CareEngine(CareState(mood=95.0, energy=5.0, last_updated=1000.0))

        outcome = engine.act("play", now=1000.0)

        self.assertTrue(outcome.ok)
        self.assertEqual(engine.state.mood, 100.0)
        self.assertEqual(engine.state.energy, 0.0)

    def test_level_up_detected_on_bond_gain(self):
        engine = CareEngine(CareState(bond=19.0, last_updated=1000.0))

        outcome = engine.act("wipe", now=1000.0)

        self.assertTrue(outcome.ok)
        self.assertTrue(outcome.leveled_up)
        self.assertEqual((outcome.level, outcome.level_name), (2, "熟悉"))
        self.assertIn("Lv.2", outcome.message)

    def test_wake_adds_bond(self):
        engine = CareEngine(CareState(bond=0.0, energy=30.0, last_updated=1000.0))

        outcome = engine.wake(now=1010.0)

        self.assertTrue(outcome.ok)
        self.assertEqual(engine.state.bond, 1.0)
        self.assertAlmostEqual(engine.state.energy, 40.0, places=3)

    def test_level_boundaries(self):
        cases = [(0, 1), (19.99, 1), (20, 2), (44.9, 2), (45, 3), (75, 4), (114.9, 4), (115, 5), (999, 5)]
        for bond, expected in cases:
            with self.subTest(bond=bond):
                self.assertEqual(level_for_bond(bond)[0], expected)

    def test_badge_priority(self):
        engine = CareEngine(CareState(hunger=10.0, clean=10.0, mood=10.0, energy=10.0, last_updated=1000.0))
        self.assertEqual(engine.badge(now=1000.0), "dirty")

        engine = CareEngine(CareState(hunger=10.0, clean=60.0, mood=10.0, energy=10.0, last_updated=1000.0))
        self.assertEqual(engine.badge(now=1000.0), "hungry")

        engine = CareEngine(CareState(hunger=60.0, clean=60.0, mood=10.0, energy=10.0, last_updated=1000.0))
        self.assertEqual(engine.badge(now=1000.0), "sleepy")

        engine = CareEngine(CareState(hunger=60.0, clean=60.0, mood=10.0, energy=60.0, last_updated=1000.0))
        self.assertEqual(engine.badge(now=1000.0), "sad")

        engine = CareEngine(CareState(hunger=60.0, clean=60.0, mood=60.0, energy=60.0, last_updated=1000.0))
        self.assertEqual(engine.badge(now=1000.0), "")


class CareStoreTests(unittest.TestCase):
    def test_save_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CareStore(Path(tmp) / "care_state.json")
            engine = CareEngine(CareState(hunger=55.0, clean=66.0, mood=77.0, energy=88.0, bond=30.0, last_updated=1000.0))
            engine.act("feed", "cake", now=1000.0)

            store.save(engine)
            loaded = store.load()

            self.assertEqual(loaded.snapshot(), engine.snapshot())
            self.assertEqual(loaded.state.last_actions, engine.state.last_actions)
            self.assertEqual(loaded.level_info(), engine.level_info())

    def test_missing_or_corrupt_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = CareStore(Path(tmp) / "missing.json").load()
            self.assertEqual(missing.snapshot()["hunger"], int(DEFAULT_STATS["hunger"]))

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text("{not json", encoding="utf-8")
            broken = CareStore(bad_path).load()
            self.assertEqual(broken.snapshot()["clean"], int(DEFAULT_STATS["clean"]))

    def test_from_dict_clamps_invalid_values(self):
        state = CareState.from_dict(
            {
                "hunger": 999,
                "clean": -5,
                "mood": "oops",
                "energy": float("nan"),
                "bond": -20,
                "last_updated": 1234.0,
                "fresh_until": -9,
                "last_actions": {"feed": "bad", "bath": 100.0, "ok": True},
            }
        )

        self.assertEqual(state.hunger, 100.0)
        self.assertEqual(state.clean, 0.0)
        self.assertEqual(state.mood, DEFAULT_STATS["mood"])
        self.assertEqual(state.energy, DEFAULT_STATS["energy"])
        self.assertEqual(state.bond, 0.0)
        self.assertEqual(state.last_updated, 1234.0)
        self.assertEqual(state.fresh_until, 0.0)
        self.assertEqual(state.last_actions, {"bath": 100.0})


if __name__ == "__main__":
    unittest.main()
