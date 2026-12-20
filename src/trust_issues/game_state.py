"""Global run state, progression, settings, and persistence for Trust-Issues."""

from __future__ import annotations

import math
from typing import Any, Callable

import pygame

from .ai.adaptive_ai_brain import sanitize_ai_memory
from .config import GEARS_PER_LEVEL, LEVEL_DATA, LEVEL_GEAR_THRESHOLDS, LEVEL_TITLES, NUM_LEVELS
from .math_utils import clampi, snappedf
from .storage import LocalStorage

RECORDS_KEY = "trust_issues_records"
RUN_KEY = "trust_issues_run"
SETTINGS_KEY = "trust_issues_settings"
AI_MEMORY_KEY = "trust_issues_ai_memory"

DEFAULT_KEY_BINDINGS: dict[str, int] = {
    "move_left": pygame.K_a,
    "move_right": pygame.K_d,
    "jump": pygame.K_SPACE,
    "dash": pygame.K_LSHIFT,
    "retry": pygame.K_r,
    "pause": pygame.K_ESCAPE,
    "ai_debug": pygame.K_F3,
    "bot_toggle": pygame.K_b,
}

KEY_ACTION_LABELS: list[tuple[str, str]] = [
    ("move_left", "Move Left"),
    ("move_right", "Move Right"),
    ("jump", "Jump"),
    ("dash", "Quick Dash"),
    ("retry", "Retry Stage"),
    ("pause", "Pause Menu"),
    ("ai_debug", "AI Debug View"),
    ("bot_toggle", "Autonomous Bot"),
]


def format_key_name(key_code):
    #return readable name for the key
    special = {
        pygame.K_SPACE: "Space",
        pygame.K_LSHIFT: "LShift",
        pygame.K_RSHIFT: "RShift",
        pygame.K_LCTRL: "LCtrl",
        pygame.K_RCTRL: "RCtrl",
        pygame.K_LALT: "LAlt",
        pygame.K_RALT: "RAlt",
        pygame.K_ESCAPE: "Esc",
        pygame.K_RETURN: "Enter",
        pygame.K_TAB: "Tab",
        pygame.K_BACKSPACE: "Back",
        pygame.K_LEFT: "Left",
        pygame.K_RIGHT: "Right",
        pygame.K_UP: "Up",
        pygame.K_DOWN: "Down",
    }
    if key_code in special:
        return special[key_code]
    name = pygame.key.name(key_code)
    if len(name) <= 3:
        return name.upper()
    return name.title()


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
        self.stage_intro_active: bool = False
        self.story_return_to_title: bool = False
        self.level_gears_temp: list[str] = []

        self.best_deaths: int = -1
        self.best_time: float = -1.0
        self.total_clears: int = 0
        self.last_level_new_record: bool = False
        self.last_level_rating_gears: list[str] = []
        self.last_level_gear_count: int = 0
        self.unlocked_level: int = 1
        self.has_seen_intro: bool = False
        self.level_stats: dict[str, dict[str, Any]] = {}

        self.has_saved_run: bool = False
        self.saved_level: int = 1
        self.saved_deaths: int = 0
        self.saved_time: float = 0.0

        self.sound_enabled: bool = True
        self.game_sound_enabled: bool = True
        self.music_enabled: bool = True
        self.game_sound_volume: float = 1.0
        self.music_volume: float = 1.0
        self.screen_shake_enabled: bool = True
        self.reduce_flash_enabled: bool = False
        self.key_bindings: dict[str, int] = dict(DEFAULT_KEY_BINDINGS)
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
                "bestGears": -1,
                "ratingGears": [],
                "starCriteriaVersion": 0,
                "gears": [],
            }

    def _load_persistent_data(self) -> None:
        sd = self.storage.get_value(SETTINGS_KEY, None)
        if isinstance(sd, dict):
            self.sound_enabled = bool(sd.get("soundEnabled", True))
            self.game_sound_enabled = bool(sd.get("gameSoundEnabled", self.sound_enabled))
            self.music_enabled = bool(sd.get("musicEnabled", self.sound_enabled))
            self.game_sound_volume = max(0.0, min(1.0, _finite_float(sd.get("gameSoundVolume"), 1.0)))
            self.music_volume = max(0.0, min(1.0, _finite_float(sd.get("musicVolume"), 1.0)))
            self.screen_shake_enabled = bool(sd.get("screenShakeEnabled", True))
            self.reduce_flash_enabled = bool(sd.get("reduceFlashEnabled", False))
            self.has_seen_intro = bool(sd.get("hasSeenIntro", False))
            kb = sd.get("keyBindings")
            if isinstance(kb, dict):
                for action, default_key in DEFAULT_KEY_BINDINGS.items():
                    val = kb.get(action, default_key)
                    if isinstance(val, int) and not isinstance(val, bool):
                        self.key_bindings[action] = val
        self.sound_enabled = self.game_sound_enabled and self.music_enabled
        if self.audio is not None:
            self.audio.set_sfx_muted(not self.game_sound_enabled)
            self.audio.set_music_muted(not self.music_enabled)
            self.audio.set_sfx_volume(self.game_sound_volume)
            self.audio.set_music_volume(self.music_volume)

        old_stage_layout = False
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
                old_stage_layout = "6" not in raw_ls and "5" in raw_ls
                stage_order_version = int(_finite_float(d.get("stageOrderVersion"), 0.0))
                stage_order_swapped = stage_order_version < 1 and not old_stage_layout
                for key in list(self.level_stats.keys()):
                    source_key = key
                    if stage_order_swapped and key == "5":
                        source_key = "6"
                    elif stage_order_swapped and key == "6":
                        source_key = "5"
                    item = raw_ls.get(source_key)
                    if isinstance(item, dict):
                        gears_clean: list[str] = []
                        raw_gears = item.get("gears")
                        if isinstance(raw_gears, list):
                            for g in raw_gears:
                                gs = str(g)
                                if stage_order_swapped and key == "5":
                                    gs = gs.replace("g6_", "g5_")
                                elif stage_order_swapped and key == "6":
                                    gs = gs.replace("g5_", "g6_")
                                if gs and gs not in gears_clean:
                                    gears_clean.append(gs)
                        raw_rating_gears = item.get("ratingGears")
                        if not isinstance(raw_rating_gears, list):
                            raw_rating_gears = (
                                (["bronze"] if item.get("completed", False) else [])
                                + (["silver"] if len(gears_clean) >= GEARS_PER_LEVEL else [])
                            )
                        best_deaths = int(_finite_float(item.get("bestDeaths"), -1.0))
                        best_time = _finite_float(item.get("bestTime"), -1.0)
                        best_gears = int(_finite_float(item.get("bestGears"), len(gears_clean)))
                        star_criteria_version = int(_finite_float(item.get("starCriteriaVersion"), 0.0))
                        rating_gears = [
                            tier for tier in ("bronze", "silver", "gold") if tier in raw_rating_gears
                        ]
                        if star_criteria_version < 2:
                            rating_gears = [tier for tier in rating_gears if tier != "silver"]
                            best_gears = -1
                        self.level_stats[key] = {
                            "completed": bool(item.get("completed", False)),
                            "bestDeaths": best_deaths,
                            "bestTime": best_time,
                            "bestGears": best_gears,
                            "ratingGears": rating_gears,
                            "starCriteriaVersion": star_criteria_version,
                            "gears": gears_clean,
                        }
                if old_stage_layout:
                    old_final = raw_ls.get("5")
                    if isinstance(old_final, dict) and old_final.get("completed", False):
                        self.unlocked_level = NUM_LEVELS
                if stage_order_version < 1:
                    d["stageOrderVersion"] = 1
                    d["levelStats"] = self.level_stats
                    self.storage.set_value(RECORDS_KEY, d)

        rd = self.storage.get_value(RUN_KEY, None)
        if isinstance(rd, dict):
            lvl = int(_finite_float(rd.get("currentLevel"), 1.0))
            run_order_version = int(_finite_float(rd.get("stageOrderVersion"), 0.0))
            if run_order_version < 1:
                if not old_stage_layout and lvl in (5, 6):
                    lvl = 11 - lvl
                rd["currentLevel"] = lvl
                rd["stageOrderVersion"] = 1
                self.storage.set_value(RUN_KEY, rd)
            if 1 <= lvl <= NUM_LEVELS:
                self.has_saved_run = True
                self.saved_level = lvl
                self.saved_deaths = max(0, int(_finite_float(rd.get("deaths"), 0.0)))
                self.saved_time = max(0.0, _finite_float(rd.get("elapsedTime"), 0.0))

        self.ai_memory = sanitize_ai_memory(self.storage.get_value(AI_MEMORY_KEY, None))

    def save_records(self) -> None:
        self.storage.set_value(
            RECORDS_KEY,
            {
                "schemaVersion": 2,
                "stageOrderVersion": 1,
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
                "gameSoundEnabled": self.game_sound_enabled,
                "musicEnabled": self.music_enabled,
                "gameSoundVolume": self.game_sound_volume,
                "musicVolume": self.music_volume,
                "screenShakeEnabled": self.screen_shake_enabled,
                "reduceFlashEnabled": self.reduce_flash_enabled,
                "hasSeenIntro": self.has_seen_intro,
                "keyBindings": dict(self.key_bindings),
            },
        )

    def save_ai_memory(self) -> None:
        self.ai_memory = sanitize_ai_memory(self.ai_memory)
        self.storage.set_value(AI_MEMORY_KEY, self.ai_memory)

    def reset_ai_memory(self) -> None:
        self.ai_memory = {}
        self.storage.delete_key(AI_MEMORY_KEY)

    def tick_timer(self, dt: float, paused: bool) -> None:
        if self.is_running_timer and not paused and not self.is_transitioning and not self.stage_intro_active:
            self.elapsed_time += dt
            self.level_elapsed_time += dt
            self._auto_save_accum += dt
            if self._auto_save_accum >= 10.0:
                self._auto_save_accum = 0.0
                self.save_run_checkpoint()

    def set_sound_enabled(self, enabled: bool) -> None:
        self.sound_enabled = enabled
        self.game_sound_enabled = enabled
        self.music_enabled = enabled
        if self.audio is not None:
            self.audio.set_muted(not self.sound_enabled)
        self.save_settings()

    def set_game_sound_enabled(self, enabled: bool) -> None:
        self.game_sound_enabled = enabled
        self.sound_enabled = self.game_sound_enabled and self.music_enabled
        if self.audio is not None:
            self.audio.set_sfx_muted(not enabled)
        self.save_settings()

    def set_music_enabled(self, enabled: bool) -> None:
        self.music_enabled = enabled
        self.sound_enabled = self.game_sound_enabled and self.music_enabled
        if self.audio is not None:
            self.audio.set_music_muted(not enabled)
        self.save_settings()

    def set_game_sound_volume(self, volume: float) -> None:
        self.game_sound_volume = max(0.0, min(1.0, float(volume)))
        if self.audio is not None:
            self.audio.set_sfx_volume(self.game_sound_volume)
        self.save_settings()

    def set_music_volume(self, volume: float) -> None:
        self.music_volume = max(0.0, min(1.0, float(volume)))
        if self.audio is not None:
            self.audio.set_music_volume(self.music_volume)
        self.save_settings()

    def set_screen_shake_enabled(self, enabled: bool) -> None:
        self.screen_shake_enabled = enabled
        self.save_settings()

    def set_reduce_flash_enabled(self, enabled: bool) -> None:
        self.reduce_flash_enabled = bool(enabled)
        self.save_settings()

    def find_key_conflict(self, action, key_code):
        #check if another action already uses this key
        for other_action, bound_key in self.key_bindings.items():
            if other_action != action and bound_key == int(key_code):
                return other_action
        return None

    def set_key_binding(self, action, key_code):
        if action not in DEFAULT_KEY_BINDINGS:
            return None
        conflict = self.find_key_conflict(action, key_code)
        if conflict is not None:
            return conflict
        self.key_bindings[action] = int(key_code)
        self.save_settings()
        return None

    def reset_single_key_binding(self, action):
        #reset one key back to its default
        if action not in DEFAULT_KEY_BINDINGS:
            return None
        return self.set_key_binding(action, DEFAULT_KEY_BINDINGS[action])

    def reset_key_bindings(self):
        self.key_bindings = dict(DEFAULT_KEY_BINDINGS)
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
        self.reset_ai_memory()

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
                "stageOrderVersion": 1,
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

    def begin_level(self, lvl: int, reset_level_stats: bool = True) -> None:
        self.current_level = clampi(lvl, 1, NUM_LEVELS)
        if reset_level_stats:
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

    def get_current_attempt_gear_count(self) -> int:
        return min(GEARS_PER_LEVEL, len(self.level_gears_temp))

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

    def get_total_earned_stars(self) -> int:
        total = 0
        for i in range(1, NUM_LEVELS + 1):
            st = self.level_stats.get(str(i), {})
            total += min(GEARS_PER_LEVEL, len(st.get("ratingGears", [])))
        return total

    def get_level_stat(self, lvl: int) -> dict[str, Any]:
        return self.level_stats.get(
            str(lvl),
            {
                "completed": False,
                "bestDeaths": -1,
                "bestTime": -1.0,
                "bestGears": -1,
                "ratingGears": [],
                "starCriteriaVersion": 0,
                "gears": [],
            },
        )

    def bank_current_level_stats(self) -> None:
        key = str(self.current_level)
        st = dict(
            self.level_stats.get(
                key,
                {
                    "completed": False,
                    "bestDeaths": -1,
                    "bestTime": -1.0,
                    "bestGears": -1,
                    "ratingGears": [],
                    "starCriteriaVersion": 0,
                    "gears": [],
                },
            )
        )
        st["completed"] = True
        st["starCriteriaVersion"] = 2
        banked = list(st.get("gears", []))
        prev_gear_count = int(st.get("bestGears", len(banked)))
        prev_time = float(st.get("bestTime", -1.0))
        prev_deaths = int(st.get("bestDeaths", -1))
        run_gear_count = min(GEARS_PER_LEVEL, len(self.level_gears_temp))
        self.last_level_gear_count = run_gear_count
        for tg in self.level_gears_temp:
            if tg not in banked:
                banked.append(tg)
        st["gears"] = banked
        run_rating_gears = {"bronze"}
        if run_gear_count >= GEARS_PER_LEVEL:
            run_rating_gears.add("silver")
        max_deaths, max_time = LEVEL_GEAR_THRESHOLDS[self.current_level - 1]
        if self.level_deaths <= max_deaths and self.level_elapsed_time <= max_time:
            run_rating_gears.add("gold")
        rating_gears = set(st.get("ratingGears", []))
        rating_gears |= run_rating_gears
        st["ratingGears"] = [tier for tier in ("bronze", "silver", "gold") if tier in rating_gears]
        self.last_level_rating_gears = [
            tier for tier in ("bronze", "silver", "gold") if tier in run_rating_gears
        ]
        run_time = snappedf(self.level_elapsed_time, 0.1)
        self.last_level_new_record = (
            prev_gear_count < 0
            or run_gear_count > prev_gear_count
            or (
                run_gear_count == prev_gear_count
                and (
                    prev_time < 0.0
                    or run_time < prev_time
                    or (run_time == prev_time and (prev_deaths < 0 or self.level_deaths < prev_deaths))
                )
            )
        )
        if self.last_level_new_record:
            st["bestGears"] = run_gear_count
            st["bestTime"] = run_time
            st["bestDeaths"] = self.level_deaths
        self.level_stats[key] = st
        self.level_gears_temp.clear()

        if self.current_level < NUM_LEVELS:
            self.unlocked_level = max(self.unlocked_level, self.current_level + 1)
            self.has_saved_run = True
            self.saved_level = self.current_level + 1
            self.saved_deaths = self.deaths
            self.saved_time = self.elapsed_time
            self.storage.set_value(
                RUN_KEY,
                {
                    "schemaVersion": 1,
                    "stageOrderVersion": 1,
                    "currentLevel": self.saved_level,
                    "deaths": self.saved_deaths,
                    "elapsedTime": snappedf(self.saved_time, 0.1),
                },
            )

    def complete_current_level(self) -> str:
        """Bank stats and return `'next_level'` or `'victory'`."""
        if self.audio is not None:
            sfx_name = "win" if self.current_level < NUM_LEVELS else "victory"
            self.audio.play_sfx(sfx_name)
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
