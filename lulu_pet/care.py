from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 养成玩法的核心数值与规则（纯 Python，不依赖 Qt，方便单测与复用）。

MAX_STAT = 100.0
STAT_KEYS = ("hunger", "clean", "mood", "energy", "bond")
# 每小时自然衰减速度；亲密度不衰减。
DECAY_PER_HOUR = {"hunger": 5.0, "clean": 3.0, "mood": 2.0, "energy": 2.5}
# 饱食或清洁低于该值时，心情额外每小时 -2。
LOW_STAT_THRESHOLD = 30.0
LOW_STAT_PENALTY_PER_HOUR = 2.0
# 离线（程序关闭）期间最多按 12 小时结算衰减。
OFFLINE_DECAY_CAP_SECONDS = 12 * 3600
# 两次状态结算的最小间隔，避免 55ms 定时器每次都让数值产生微小变化。
TICK_MIN_SECONDS = 1.0
# 洗澡后的“香喷喷”时间：清洁衰减减半，并展示 clean 徽章。
FRESH_SECONDS = 600.0
FRESH_CLEAN_DECAY_SCALE = 0.5
# 哄睡期间：每秒回 1 点精力，其余衰减减半。
SLEEP_ENERGY_PER_SECOND = 1.0
SLEEP_DECAY_SCALE = 0.5

DEFAULT_STATS = {"hunger": 80.0, "clean": 85.0, "mood": 82.0, "energy": 90.0, "bond": 0.0}
BOND_MAX = 9999.0

STAT_LABELS = {
    "hunger": "饱食",
    "clean": "清洁",
    "mood": "心情",
    "energy": "精力",
    "bond": "亲密度",
}


@dataclass(frozen=True)
class CareFood:
    id: str
    name: str
    action: str
    effects: tuple[tuple[str, float], ...]
    summary: str = ""


def _food(food_id: str, name: str, action: str, effects: tuple[tuple[str, float], ...]) -> CareFood:
    parts = []
    for key, value in effects:
        sign = "+" if value > 0 else ""
        parts.append(f"{STAT_LABELS[key]}{sign}{int(value) if value == int(value) else value}")
    return CareFood(food_id, name, action, effects, " ".join(parts))


FOODS: tuple[CareFood, ...] = (
    _food("fish", "小鱼干", "eat_fish", (("hunger", 30.0), ("mood", 5.0))),
    _food("riceball", "饭团", "eat_riceball", (("hunger", 35.0), ("energy", 5.0))),
    _food("cake", "小蛋糕", "eat_cake", (("hunger", 20.0), ("mood", 12.0))),
    _food("icecream", "冰淇淋", "eat_icecream", (("hunger", 15.0), ("mood", 15.0))),
    _food("milktea", "奶茶", "eat_milktea", (("hunger", 12.0), ("energy", 10.0), ("mood", 8.0))),
    _food("coffee", "咖啡", "eat_coffee", (("hunger", 8.0), ("energy", 20.0), ("mood", 4.0))),
)
FOOD_BY_ID = {food.id: food for food in FOODS}

# 行为冷却（秒）；check_status / sleep 不设冷却。
COOLDOWNS = {"feed": 20.0, "bath": 120.0, "wipe": 30.0, "play": 45.0}
ACTION_LABELS = {
    "feed": "喂食",
    "bath": "洗澡",
    "wipe": "擦脸",
    "play": "陪玩",
    "sleep": "哄睡",
    "check_status": "看状态",
    "wake": "叫醒",
    "celebrate": "庆祝",
}
BOND_GAINS = {"feed": 1.0, "bath": 3.0, "wipe": 1.0, "play": 3.0}
BOND_WAKE_GAIN = 1.0

# (等级, 所需亲密度下限, 等级名)
LEVELS: tuple[tuple[int, float, str], ...] = (
    (1, 0.0, "初识"),
    (2, 20.0, "熟悉"),
    (3, 45.0, "亲近"),
    (4, 75.0, "黏人"),
    (5, 115.0, "形影不离"),
)

# 动作专属数值效果（食物除外）。
ACTION_EFFECTS: dict[str, tuple[tuple[str, float], ...]] = {
    "bath": (("clean", 100.0), ("mood", 5.0)),
    "wipe": (("clean", 25.0), ("mood", 2.0)),
    "play": (("mood", 25.0), ("energy", -10.0)),
}

ACTION_LINES = {
    "bath": "洗得香喷喷啦～",
    "wipe": "擦擦脸，舒服多了。",
    "play": "陪噜噜玩一会儿，好开心！",
    "sleep": "噜噜去睡觉啦，点一下可以叫醒我～",
    "check_status": "",
    "wake": "睡醒啦～精神满满！",
}


@dataclass
class CareState:
    hunger: float = DEFAULT_STATS["hunger"]
    clean: float = DEFAULT_STATS["clean"]
    mood: float = DEFAULT_STATS["mood"]
    energy: float = DEFAULT_STATS["energy"]
    bond: float = DEFAULT_STATS["bond"]
    last_updated: float = field(default_factory=time.time)
    fresh_until: float = 0.0
    last_actions: dict[str, float] = field(default_factory=dict)

    @classmethod
    def fresh(cls, now: float | None = None) -> "CareState":
        return cls(last_updated=time.time() if now is None else float(now))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CareState":
        def number(key: str, default: float) -> float:
            value = data.get(key, default)
            if isinstance(value, bool):
                return float(default)
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                return float(default)
            return parsed if math.isfinite(parsed) else float(default)

        last_actions: dict[str, float] = {}
        raw_actions = data.get("last_actions")
        if isinstance(raw_actions, dict):
            for key, value in raw_actions.items():
                if isinstance(key, str) and not isinstance(value, bool):
                    try:
                        parsed = float(value)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(parsed):
                        last_actions[key] = parsed

        return cls(
            hunger=_clamp_stat("hunger", number("hunger", DEFAULT_STATS["hunger"])),
            clean=_clamp_stat("clean", number("clean", DEFAULT_STATS["clean"])),
            mood=_clamp_stat("mood", number("mood", DEFAULT_STATS["mood"])),
            energy=_clamp_stat("energy", number("energy", DEFAULT_STATS["energy"])),
            bond=_clamp_stat("bond", number("bond", DEFAULT_STATS["bond"])),
            last_updated=number("last_updated", time.time()),
            fresh_until=max(0.0, number("fresh_until", 0.0)),
            last_actions=last_actions,
        )


@dataclass
class CareOutcome:
    ok: bool
    action: str
    animation: str = ""
    message: str = ""
    reason: str = ""
    changes: dict[str, float] = field(default_factory=dict)
    leveled_up: bool = False
    level: int = 1
    level_name: str = "初识"
    food_id: str = ""


def _clamp_stat(key: str, value: float) -> float:
    upper = BOND_MAX if key == "bond" else MAX_STAT
    return max(0.0, min(upper, float(value)))


def level_for_bond(bond: float) -> tuple[int, str]:
    current = LEVELS[0]
    for item in LEVELS:
        if bond >= item[1]:
            current = item
        else:
            break
    return current[0], current[2]


class CareEngine:
    def __init__(self, state: CareState | None = None):
        self.state = state or CareState.fresh()

    # ---- 持久化 ----
    def to_dict(self) -> dict[str, Any]:
        st = self.state
        return {
            "hunger": round(st.hunger, 2),
            "clean": round(st.clean, 2),
            "mood": round(st.mood, 2),
            "energy": round(st.energy, 2),
            "bond": round(st.bond, 2),
            "last_updated": round(st.last_updated, 3),
            "fresh_until": round(st.fresh_until, 3),
            "last_actions": {key: round(value, 3) for key, value in st.last_actions.items()},
        }

    def snapshot(self) -> dict[str, int]:
        st = self.state
        return {
            "hunger": int(round(st.hunger)),
            "clean": int(round(st.clean)),
            "mood": int(round(st.mood)),
            "energy": int(round(st.energy)),
            "bond": int(round(st.bond)),
        }

    # ---- 数值结算 ----
    def tick(self, now: float | None = None, sleeping: bool = False) -> bool:
        """按真实时间结算衰减（或睡眠回复）；返回本状态是否有变化。"""
        now = time.time() if now is None else float(now)
        st = self.state
        dt = now - st.last_updated
        if dt < TICK_MIN_SECONDS:
            return False
        if dt > OFFLINE_DECAY_CAP_SECONDS:
            dt = OFFLINE_DECAY_CAP_SECONDS
        hours = dt / 3600.0
        decay_scale = SLEEP_DECAY_SCALE if sleeping else 1.0

        before = {key: getattr(st, key) for key in STAT_KEYS}

        penalty = 0.0
        if not sleeping:
            if st.hunger < LOW_STAT_THRESHOLD:
                penalty += LOW_STAT_PENALTY_PER_HOUR
            if st.clean < LOW_STAT_THRESHOLD:
                penalty += LOW_STAT_PENALTY_PER_HOUR

        clean_decay = DECAY_PER_HOUR["clean"] * hours * decay_scale
        if now < st.fresh_until:
            clean_decay *= FRESH_CLEAN_DECAY_SCALE

        st.hunger = _clamp_stat("hunger", st.hunger - DECAY_PER_HOUR["hunger"] * hours * decay_scale)
        st.clean = _clamp_stat("clean", st.clean - clean_decay)
        st.mood = _clamp_stat("mood", st.mood - (DECAY_PER_HOUR["mood"] + penalty) * hours * decay_scale)
        if sleeping:
            st.energy = _clamp_stat("energy", st.energy + SLEEP_ENERGY_PER_SECOND * dt)
        else:
            st.energy = _clamp_stat("energy", st.energy - DECAY_PER_HOUR["energy"] * hours)
        st.last_updated = now
        return any(abs(getattr(st, key) - before[key]) > 1e-6 for key in STAT_KEYS)

    def level_info(self, bond: float | None = None) -> tuple[int, str]:
        return level_for_bond(self.state.bond if bond is None else bond)

    def cooldown_remaining(self, action: str, now: float | None = None) -> float:
        cooldown = COOLDOWNS.get(action, 0.0)
        if cooldown <= 0:
            return 0.0
        now = time.time() if now is None else float(now)
        last = self.state.last_actions.get(action)
        if last is None:
            return 0.0
        return max(0.0, last + cooldown - now)

    def badge(self, now: float | None = None) -> str:
        """头顶徽章：同一时间只展示一个，按紧急程度取优先级最高者。"""
        now = time.time() if now is None else float(now)
        st = self.state
        if st.clean < LOW_STAT_THRESHOLD:
            return "dirty"
        if st.hunger < 25.0:
            return "hungry"
        if st.energy < 25.0:
            return "sleepy"
        if st.mood < 20.0:
            return "sad"
        if st.mood >= 80.0:
            return "happy"
        if st.clean >= 90.0 and now < st.fresh_until:
            return "clean"
        return ""

    # ---- 互动 ----
    def act(self, action: str, food_id: str | None = None, now: float | None = None) -> CareOutcome:
        now = time.time() if now is None else float(now)
        self.tick(now)
        st = self.state
        label = ACTION_LABELS.get(action, action)

        food: CareFood | None = None
        if action == "feed":
            food = FOOD_BY_ID.get(food_id or "")
            if food is None:
                return CareOutcome(False, action, reason="没有这种食物")
            animation = food.action
        elif action in ("bath", "wipe", "play", "sleep", "check_status"):
            animation = action
        else:
            return CareOutcome(False, action, reason="未知的互动")

        remaining = self.cooldown_remaining(action, now)
        if remaining > 0:
            return CareOutcome(
                False,
                action,
                reason=f"{label}还在冷却，{math.ceil(remaining)} 秒后再来～",
            )

        before = {key: getattr(st, key) for key in STAT_KEYS}
        before_level, _ = self.level_info()

        if food is not None:
            for key, value in food.effects:
                setattr(st, key, _clamp_stat(key, getattr(st, key) + value))
        elif action in ACTION_EFFECTS:
            for key, value in ACTION_EFFECTS[action]:
                setattr(st, key, _clamp_stat(key, getattr(st, key) + value))
            if action == "bath":
                st.fresh_until = now + FRESH_SECONDS

        gain = BOND_GAINS.get(action, 0.0)
        if gain:
            st.bond = _clamp_stat("bond", st.bond + gain)
        st.last_actions[action] = now

        changes = {
            key: round(getattr(st, key) - before[key], 2)
            for key in STAT_KEYS
            if abs(getattr(st, key) - before[key]) > 1e-6
        }
        level, level_name = self.level_info()
        leveled_up = level > before_level
        if leveled_up:
            message = f"亲密度升级！Lv.{level} {level_name}"
        elif food is not None:
            message = f"啊呜～{food.name}真好吃！"
        else:
            message = ACTION_LINES.get(action, "")

        return CareOutcome(
            ok=True,
            action=action,
            animation=animation,
            message=message,
            changes=changes,
            leveled_up=leveled_up,
            level=level,
            level_name=level_name,
            food_id=food.id if food else "",
        )

    def wake(self, now: float | None = None) -> CareOutcome:
        now = time.time() if now is None else float(now)
        self.tick(now, sleeping=True)
        st = self.state
        before_level, _ = self.level_info()
        st.bond = _clamp_stat("bond", st.bond + BOND_WAKE_GAIN)
        level, level_name = self.level_info()
        leveled_up = level > before_level
        message = f"亲密度升级！Lv.{level} {level_name}" if leveled_up else ACTION_LINES["wake"]
        return CareOutcome(
            ok=True,
            action="wake",
            message=message,
            changes={"bond": BOND_WAKE_GAIN},
            leveled_up=leveled_up,
            level=level,
            level_name=level_name,
        )


class CareStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> CareEngine:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return CareEngine(CareState.from_dict(data))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
        return CareEngine()

    def save(self, engine: CareEngine) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_name(self.path.name + ".tmp")
        temp_path.write_text(json.dumps(engine.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(self.path)
