"""Global run state, progression, settings, and persistence for Trust-Issues."""

from __future__ import annotations

import math
from typing import Any, Callable

from .config import GEARS_PER_LEVEL, LEVEL_DATA, LEVEL_TITLES, NUM_LEVELS
from .math_utils import clampi, snappedf
from .storage import LocalStorage

RECORDS_KEY = "trust_issues_records"
RUN_KEY = "trust_issues_run"
SETTINGS_KEY = "trust_issues_settings"


def _finite_float(val: Any, fallback: float) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        f = float(val)
        if not math.isnan(f) and not math.isinf(f):
            return f
    return fallback


class GameState:
    """Centralized game progression, settings, timers, and AI memory."""

    def __init__(self, storage: LocalStorage | None = None, audio: Any = None) -> None:
        self.storage = storage or LocalStorage()
        self.audio = audio

        self.current_level: int = 1
        self.deaths: int = 0
        self.level_deaths: int = 0
        self.attempt_count: int = 0
        self.elapsed_time: float = 0.0
        self.level_elapsed_time: float = 0.0
        self.is_running_timer: bool = False
        self.is_transitioning: bool = False
        self.last_plan_signatures: dict[int, str] = {}

        self.stage_intro_pending: bool = False
        self.story_return_to_title: bool = False
        self.level_gears_temp: list[str] = []

        self.best_deaths: int = -1
        self.best_time: float = -1.0
        self.total_clears: int = 0
        self.unlocked_level: int = 1
        self.has_seen_intro: bool = False
        self.level_stats: dict[str, dict[str, Any]] = {}

        self.has_saved_run: bool = False
        self.saved_level: int = 1
        self.saved_deaths: int = 0
        self.saved_time: float = 0.0

        self.sound_enabled: bool = True
        self.screen_shake_enabled: bool = True
        self.ai_debug_enabled: bool = False
        self.bot_player_enabled: bool = False
        self.ai_memory: dict[str, dict[str, Any]] = {}

        self._auto_save_accum: float = 0.0

        # Observer callbacks
        self.on_feed: list[Callable[[str, str, tuple[int, int, int]], None]] = []
        self.on_dash_state: list[Callable[[float, bool], None]] = []
        self.on_ai_debug_toggled: list[Callable[[bool], None]] = []
        self.on_bot_toggled: list[Callable[[bool], None]] = []

        self._init_default_level_stats()
        self._load_persistent_data()

    def _init_default_level_stats(self) -> None:
        self.level_stats.clear()
        for i in range(1, NUM_LEVELS + 1):
            self.level_stats[str(i)] = {
                "completed": False,
                "bestDeaths": -1,
                "bestTime": -1.0,
                "gears": [],
            }

    def _load_persistent_data(self) -> None:
        sd = self.storage.get_value(SETTINGS_KEY, None)
        if isinstance(sd, dict):
            self.sound_enabled = bool(sd.get("soundEnabled", True))
            self.screen_shake_enabled = bool(sd.get("screenShakeEnabled", True))
            self.has_seen_intro = bool(sd.get("hasSeenIntro", False))
        if self.audio is not None:
            self.audio.set_muted(not self.sound_enabled)

        d = self.storage.get_value(RECORDS_KEY, None)
        if isinstance(d, dict):
            self.best_deaths = int(_finite_float(d.get("bestDeaths"), -1.0))
            self.best_time = _finite_float(d.get("bestTime"), -1.0)
            self.total_clears = max(0, int(_finite_float(d.get("totalClears"), 0.0)))
            self.unlocked_level = clampi(int(_finite_float(d.get("unlockedLevel"), 1.0)), 1, NUM_LEVELS)
            if isinstance(d.get("hasSeenIntro"), bool):
                self.has_seen_intro = bool(d["hasSeenIntro"])
            raw_ls = d.get("levelStats")
            if isinstance(raw_ls, dict):
                for key in list(self.level_stats.keys()):
                    item = raw_ls.get(key)
                    if isinstance(item, dict):
                        gears_clean: list[str] = []
                        raw_gears = item.get("gears")
                        if isinstance(raw_gears, list):
                            for g in raw_gears:
                                gs = str(g)
                                if gs and gs not in gears_clean:
                                    gears_clean.append(gs)
                        self.level_stats[key] = {
                            "completed": bool(item.get("completed", False)),
                            "bestDeaths": int(_finite_float(item.get("bestDeaths"), -1.0)),
                            "bestTime": _finite_float(item.get("bestTime"), -1.0),
                            "gears": gears_clean,
                        }

        rd = self.storage.get_value(RUN_KEY, None)
        if isinstance(rd, dict):
            lvl = int(_finite_float(rd.get("currentLevel"), 1.0))
            if 1 <= lvl <= NUM_LEVELS:
                self.has_saved_run = True
                self.saved_level = lvl
                self.saved_deaths = max(0, int(_finite_float(rd.get("deaths"), 0.0)))
                self.saved_time = max(0.0, _finite_float(rd.get("elapsedTime"), 0.0))

    def save_records(self) -> None:
        self.storage.set_value(
            RECORDS_KEY,
            {
                "schemaVersion": 2,
                "bestDeaths": self.best_deaths,
                "bestTime": snappedf(self.best_time, 0.1) if self.best_time >= 0.0 else -1.0,
                "totalClears": self.total_clears,
                "unlockedLevel": self.unlocked_level,
                "hasSeenIntro": self.has_seen_intro,
                "levelStats": self.level_stats,
            },
        )

    def save_settings(self) -> None:
        self.storage.set_value(
            SETTINGS_KEY,
            {
                "schemaVersion": 1,
                "soundEnabled": self.sound_enabled,
                "screenShakeEnabled": self.screen_shake_enabled,
                "hasSeenIntro": self.has_seen_intro,
            },
        )

    def tick_timer(self, dt: float, paused: bool) -> None:
        if self.is_running_timer and not paused and not self.is_transitioning:
            self.elapsed_time += dt
            self.level_elapsed_time += dt
            self._auto_save_accum += dt
            if self._auto_save_accum >= 10.0:
                self._auto_save_accum = 0.0
                self.save_run_checkpoint()

    def set_sound_enabled(self, enabled: bool) -> None:
        self.sound_enabled = enabled
        if self.audio is not None:
            self.audio.set_muted(not self.sound_enabled)
        self.save_settings()

    def set_screen_shake_enabled(self, enabled: bool) -> None:
        self.screen_shake_enabled = enabled
        self.save_settings()

    def set_ai_debug_enabled(self, enabled: bool) -> None:
        if self.ai_debug_enabled == enabled:
            return
        self.ai_debug_enabled = enabled
        for cb in self.on_ai_debug_toggled:
            cb(enabled)

    def set_bot_player_enabled(self, enabled: bool) -> None:
        if self.bot_player_enabled == enabled:
            return
        self.bot_player_enabled = enabled
        for cb in self.on_bot_toggled:
            cb(enabled)

    def mark_intro_seen(self) -> None:
        if not self.has_seen_intro:
            self.has_seen_intro = True
            self.save_settings()
            self.save_records()

    def reset_all_progress(self) -> None:
        self.best_deaths = -1
        self.best_time = -1.0
        self.total_clears = 0
        self.unlocked_level = 1
        self.has_seen_intro = False
        self.has_saved_run = False
        self.saved_level = 1
        self.saved_deaths = 0
        self.saved_time = 0.0
        self._init_default_level_stats()
        self.storage.delete_key(RECORDS_KEY)
        self.storage.delete_key(RUN_KEY)

    def save_run_checkpoint(self) -> None:
        if not self.is_running_timer:
            return
        self.has_saved_run = True
        self.saved_level = self.current_level
        self.saved_deaths = self.deaths
        self.saved_time = self.elapsed_time
        self.storage.set_value(
            RUN_KEY,
            {
                "schemaVersion": 1,
                "currentLevel": self.current_level,
                "deaths": self.deaths,
                "elapsedTime": snappedf(self.elapsed_time, 0.1),
            },
        )

    def prepare_new_run(self, play_story: bool = True) -> None:
        self.current_level = 1
        self.deaths = 0
        self.level_deaths = 0
        self.elapsed_time = 0.0
        self.level_elapsed_time = 0.0
        self.level_gears_temp.clear()
        self.has_saved_run = False
        self.storage.delete_key(RUN_KEY)
        if play_story:
            self.is_running_timer = false_bool()
            self.story_return_to_title = False
        else:
            self.is_running_timer = True
            self.stage_intro_pending = True

    def prepare_continue_run(self) -> tuple[str, int]:
        if self.has_saved_run:
            self.current_level = clampi(self.saved_level, 1, NUM_LEVELS)
            self.deaths = self.saved_deaths
            self.level_deaths = 0
            self.elapsed_time = self.saved_time
            self.level_elapsed_time = 0.0
            self.level_gears_temp.clear()
            self.is_running_timer = True
            self.stage_intro_pending = True
            return ("level", self.current_level)
        if self.unlocked_level > 1:
            self.prepare_level_from_select(self.unlocked_level)
            return ("level", self.current_level)
        self.prepare_new_run(True)
        return ("story", 1)

    def prepare_level_from_select(self, lvl: int) -> int:
        target = clampi(lvl, 1, NUM_LEVELS)
        self.current_level = target
        self.deaths = 0
        self.level_deaths = 0
        self.elapsed_time = 0.0
        self.level_elapsed_time = 0.0
        self.level_gears_temp.clear()
        self.is_running_timer = True
        self.stage_intro_pending = True
        return target

    def begin_level(self, lvl: int) -> None:
        self.current_level = clampi(lvl, 1, NUM_LEVELS)
        self.level_deaths = 0
        self.level_elapsed_time = 0.0
        self.level_gears_temp.clear()
        self.save_run_checkpoint()

    def record_death(self) -> None:
        self.deaths += 1
        self.level_deaths += 1

    def collect_temp_gear(self, gear_id: str) -> None:
        if gear_id not in self.level_gears_temp:
            self.level_gears_temp.append(gear_id)

    def clear_temp_gears(self) -> None:
        self.level_gears_temp.clear()

    def is_gear_banked(self, lvl: int, gear_id: str) -> bool:
        st = self.level_stats.get(str(lvl), {})
        return gear_id in st.get("gears", [])

    def get_level_collected_gear_count(self, lvl: int) -> int:
        st = self.level_stats.get(str(lvl), {})
        seen = {str(g) for g in st.get("gears", [])}
        if lvl == self.current_level:
            for tg in self.level_gears_temp:
                seen.add(tg)
        return min(GEARS_PER_LEVEL, len(seen))

    def get_total_banked_gears(self) -> int:
        total = 0
        for i in range(1, NUM_LEVELS + 1):
            st = self.level_stats.get(str(i), {})
            total += min(GEARS_PER_LEVEL, len(st.get("gears", [])))
        return total

    def get_level_stat(self, lvl: int) -> dict[str, Any]:
        return self.level_stats.get(
            str(lvl),
            {"completed": False, "bestDeaths": -1, "bestTime": -1.0, "gears": []},
        )

    def bank_current_level_stats(self) -> None:
        key = str(self.current_level)
        st = dict(
            self.level_stats.get(
                key,
                {"completed": False, "bestDeaths": -1, "bestTime": -1.0, "gears": []},
            )
        )
        st["completed"] = True
        prev_d = int(st.get("bestDeaths", -1))
        if prev_d < 0 or self.level_deaths < prev_d:
            st["bestDeaths"] = self.level_deaths
        prev_t = float(st.get("bestTime", -1.0))
        if prev_t < 0.0 or self.level_elapsed_time < prev_t:
            st["bestTime"] = snappedf(self.level_elapsed_time, 0.1)

        banked = list(st.get("gears", []))
        for tg in self.level_gears_temp:
            if tg not in banked:
                banked.append(tg)
        st["gears"] = banked
        self.level_stats[key] = st
        self.level_gears_temp.clear()

        if self.current_level < NUM_LEVELS:
            self.unlocked_level = max(self.unlocked_level, self.current_level + 1)

    def complete_current_level(self) -> str:
        """Bank stats and return `'next_level'` or `'victory'`."""
        if self.audio is not None:
            self.audio.play_sfx("win")
        self.bank_current_level_stats()
        self.save_records()
        if self.current_level < NUM_LEVELS:
            return "next_level"
        self.is_running_timer = False
        self.total_clears += 1
        if self.best_deaths < 0 or self.deaths < self.best_deaths:
            self.best_deaths = self.deaths
        if self.best_time < 0.0 or self.elapsed_time < self.best_time:
            self.best_time = self.elapsed_time
        self.has_saved_run = False
        self.save_records()
        self.storage.delete_key(RUN_KEY)
        return "victory"

    def post_agent_feed(
        self,
        speaker: str,
        message: str,
        accent: tuple[int, int, int] = (242, 107, 87),
    ) -> None:
        for cb in self.on_feed:
            cb(speaker, message, accent)

    def emit_dash_state(self, ratio: float, is_ready: bool) -> None:
        for cb in self.on_dash_state:
            cb(ratio, is_ready)

    def get_level_title(self, lvl: int) -> str:
        idx = clampi(lvl - 1, 0, len(LEVEL_TITLES) - 1)
        return LEVEL_TITLES[idx]

    def get_level_info(self, lvl: int) -> dict[str, Any]:
        idx = clampi(lvl - 1, 0, len(LEVEL_DATA) - 1)
        return dict(LEVEL_DATA[idx])

    @staticmethod
    def format_time(sec: float) -> str:
        total = max(0, int(sec))
        return f"{total // 60:02d}:{total % 60:02d}"


def false_bool() -> bool:
    return False
