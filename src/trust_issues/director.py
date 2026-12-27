"""Collective Trap Squad AI Director orchestrating negotiation, fairness, and gameplay."""

from __future__ import annotations

import inspect
import math
import random
from typing import TYPE_CHECKING, Any, Callable

import pygame

from .ai import AdaptiveAIBrain, BotPlayer, LevelSolvabilityChecker, PlayerPredictor
from .ai.adaptive_ai_brain import RECENT_PLAN_HISTORY_CAP
from .ai.opponent import Opponent
from .ai.trap_team import Observation, TrapTeam
from .config import COLS, ROWS, TILE_SIZE, VIEWPORT_H, VIEWPORT_W
from .entities import (
    AgentType,
    ExitPortal,
    GoldenGear,
    HelperNPC,
    PlayerExplorer,
    TrapAgent,
    TrapFloor,
    TrapPlatform,
    TrapSpike,
    TrapStairs,
    TrapWall,
)
from .level_loader import load_level_data
from .math_utils import RectF, Vec2, clamp, clampi
from .stage_themes import (
    StageTheme,
    apply_stage_theme_to_bg,
    get_stage_theme,
    render_antigravity_cues,
)
from .vault_fx import VaultEffects
from .vault_stone import draw_arena

try:
    from .particles import ParticleSystem
except ImportError:
    ParticleSystem = None  # type: ignore[assignment,misc]

if TYPE_CHECKING:
    from .assets import AssetManager
    from .audio import AudioManager
    from .game_state import GameState


class TrapDirector:
    """Runs one playable stage: spawns entities, negotiates AI plans, and steps physics."""

    def __init__(
        self,
        level_number: int,
        game_state: GameState,
        audio: AudioManager,
        assets: AssetManager,
        rng: random.Random | None = None,
        *,
        rl_policy=None,
    ) -> None:
        self.level_number = level_number
        self.game_state = game_state
        self.audio = audio
        self.assets = assets
        self.rng = rng or random.Random()
        self.theme: StageTheme = get_stage_theme(level_number)
        self.hitstop_timer: float = 0.0
        self.particles = ParticleSystem() if ParticleSystem is not None else None
        self._fx_time: float = 0.0
        self._sim_time: float = 0.0
        self._astar_checks_this_frame: int = 0
        self._astar_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}

        data = load_level_data(level_number)
        self.gravity_on_laugh: bool = bool(data.get("gravity_on_laugh", False))
        self.tactic_announcement: bool = bool(data.get("tactic_announcement", True))

        self.game_state.current_level = level_number
        self.game_state.attempt_count += 1
        self.game_state.is_running_timer = True

        self._base_solid_cells: set[tuple[int, int]] = {
            (int(c), int(r)) for c, r in data.get("solid_cells", [])
        }
        self._live_solid_cells: set[tuple[int, int]] = set(self._base_solid_cells)

        spawn_raw = data.get("player_spawn", [100.0, 600.0])
        spawn_pos = Vec2(float(spawn_raw[0]), float(spawn_raw[1]))
        initial_facing = -1 if spawn_pos.x > 960.0 else 1
        player_kwargs: dict[str, Any] = {
            "game_state": self.game_state,
            "audio": self.audio,
        }
        if "initial_facing" in inspect.signature(PlayerExplorer.__init__).parameters:
            player_kwargs["initial_facing"] = initial_facing
        self.player = PlayerExplorer(spawn_pos, **player_kwargs)
        self.player.initial_facing = initial_facing
        self.player._facing = initial_facing
        self.player.on_died.append(self._on_player_died)
        self._attach_player_particle_callbacks()
        self.vault_fx = None if assets.headless else VaultEffects()

        self.exit_portals: list[ExitPortal] = []
        self._goal_positions: list[Vec2] = []
        self.last_cleared_portal_pos: Vec2 | None = None
        self.on_level_cleared: list[Callable[[], None]] = []
        self.on_respawn: Callable[[Callable[[], None]], None] | None = None
        for p in data.get("portals", []):
            pos = Vec2(float(p["pos"][0]), float(p["pos"][1]))
            dodge_off = Vec2(float(p["dodge_offset"][0]), float(p["dodge_offset"][1]))
            portal = ExitPortal(
                pos=pos,
                rotation=float(p.get("rotation", 0.0)),
                dodge_once=bool(p.get("dodge_once", False)),
                dodge_offset=dodge_off,
                game_state=self.game_state,
                audio=self.audio,
            )
            portal.on_dodged.append(self._on_portal_dodged)
            portal.on_cleared.append(self._on_portal_cleared)
            self.exit_portals.append(portal)
            self._goal_positions.append(pos)
            if portal.dodge_once:
                self._goal_positions.append(pos + dodge_off)

        self.agents: list[TrapAgent] = []
        for a in data.get("agents", []):
            ag = TrapAgent(
                agent_type=AgentType(int(a["agent_type"])),
                agent_name=str(a["agent_name"]),
                pos=Vec2(float(a["pos"][0]), float(a["pos"][1])),
                audio=self.audio,
                assets=self.assets,
            )
            self.agents.append(ag)

        self.helper_npcs: list[HelperNPC] = []
        for n in data.get("helper_npcs", []):
            npc = HelperNPC(
                pos=Vec2(float(n["pos"][0]), float(n["pos"][1])),
                cheer_text=str(n["cheer_text"]),
                prank_text=str(n["prank_text"]),
                rewind_text=str(n["rewind_text"]),
                button_offset=Vec2(float(n["button_offset"][0]), float(n["button_offset"][1])),
                trigger_distance=float(n["trigger_distance"]),
                target_group_id=str(n["target_group_id"]),
                audio=self.audio,
            )
            npc.on_button_pressed.append(self._on_helper_button_pressed)
            self.helper_npcs.append(npc)

        self.golden_gears: list[GoldenGear] = []
        for g in data.get("gears", []):
            gear = GoldenGear(
                gear_id=str(g["gear_id"]),
                level_number=int(g["level_number"]),
                pos=Vec2(float(g["pos"][0]), float(g["pos"][1])),
                game_state=self.game_state,
                audio=self.audio,
            )
            self.golden_gears.append(gear)

        self.spikes: list[TrapSpike] = []
        self.walls: list[TrapWall] = []
        self.floors: list[TrapFloor] = []
        self.platforms: list[TrapPlatform] = []
        self.stairs: list[TrapStairs] = []

        self._scene_dyn_spikes: list[TrapSpike] = []
        self._scene_dyn_walls: list[TrapWall] = []
        self._scene_dyn_floors: list[TrapFloor] = []
        self._button_spikes: list[TrapSpike] = []
        self._button_spike_homes: dict[int, tuple[Vec2, int, int, float, float]] = {}
        self._button_walls: list[TrapWall] = []
        self._button_floors: list[TrapFloor] = []

        self._pool_spikes: list[TrapSpike] = []
        self._pool_walls: list[TrapWall] = []
        self._pool_floors: list[TrapFloor] = []
        self._pool_platforms: list[TrapPlatform] = []
        self._pool_stairs: list[TrapStairs] = []

        for s in data.get("spikes", []):
            sp = TrapSpike(audio=self.audio)
            sp.configure_and_reset(
                Vec2(float(s["pos"][0]), float(s["pos"][1])),
                int(s["direction"]),
                int(s["span_tiles"]),
                str(s["group_id"]),
                str(s["role"]),
                float(s["trigger_range"]),
                float(s["telegraph_time"]),
                bool(s["always_extended"]),
            )
            self.spikes.append(sp)
            if sp.role == "button" or sp.always_extended:
                self._button_spikes.append(sp)
                self._button_spike_homes[id(sp)] = (
                    sp.position,
                    int(sp.direction),
                    int(sp.span_tiles),
                    float(sp.trigger_range),
                    float(sp.telegraph_time),
                )
            else:
                self._scene_dyn_spikes.append(sp)

        for fl_d in data.get("floors", []):
            fl = TrapFloor(audio=self.audio)
            fl.configure_and_reset(
                Vec2(float(fl_d["pos"][0]), float(fl_d["pos"][1])),
                int(fl_d["width_tiles"]),
                str(fl_d["group_id"]),
                str(fl_d["role"]),
                float(fl_d["trigger_range"]),
                float(fl_d["telegraph_time"]),
                bool(fl_d["trigger_on_step"]),
                int(fl_d["depth_tiles"]),
            )
            fl.on_step_triggered.append(self._on_floor_step_triggered)
            self.floors.append(fl)
            if fl.role == "button":
                self._button_floors.append(fl)
            else:
                self._scene_dyn_floors.append(fl)

        for w_d in data.get("walls", []):
            wl = TrapWall(audio=self.audio)
            wl.configure_and_reset(
                Vec2(float(w_d["pos"][0]), float(w_d["pos"][1])),
                Vec2(float(w_d["move_offset"][0]), float(w_d["move_offset"][1])),
                int(w_d["width_tiles"]),
                int(w_d["height_tiles"]),
                str(w_d["group_id"]),
                str(w_d["role"]),
                float(w_d["trigger_range"]),
                float(w_d["telegraph_time"]),
                float(w_d["auto_return_delay"]),
            )
            self.walls.append(wl)
            if wl.role == "button":
                self._button_walls.append(wl)
            else:
                self._scene_dyn_walls.append(wl)

        self._ensure_trap_pools()

        self.predictor = PlayerPredictor()
        self.rl_policy = rl_policy
        self.bot_player = BotPlayer() if rl_policy is None else rl_policy
        self.verified_path_points: list[Vec2] = []
        self._verified_inverted_path_points: list[Vec2] = []
        self._bot_repath_cd: float = 0.0

        self._active_plan_holes: list[dict[str, Any]] = []
        self._active_plan_walls: list[dict[str, Any]] = []
        self._active_plan_spikes: list[dict[str, Any]] = []

        self._tactic_profile: int = 0
        self._strategy_name: str = "Ambush Sync"
        self._active_spike_arm: dict[str, Any] = AdaptiveAIBrain.SPIKE_ARMS[1]
        self._active_wall_genome: dict[str, Any] = {
            "range_mult": 1.0,
            "telegraph_scale": 1.0,
            "combo_weight": 1.0,
            "lead_time": 0.16,
            "fitness": 0.5,
        }
        self._coord_approved: int = 0
        self._coord_vetoed: int = 0
        self._last_verify_ms: float = 0.0
        self._path_verified: bool = True
        self._last_fuzzy_decision: dict[str, Any] = {
            "mode": "PATROL",
            "mu_land_close": 0.0,
            "mu_airborne": 0.0,
            "mu_player_near": 0.0,
            "disrupt_rule": 0.0,
            "disrupt_strength": 0.0,
        }
        self._last_stair_visits: list[int] = [0] * len(AdaptiveAIBrain.STAIR_CONFIGS)
        self._attempt_spike_pressures: int = 0
        self._attempt_wall_pressures: int = 0
        self._spike_pressured_ids: set[int] = set()
        self._wall_pressured_ids: set[int] = set()

        self.team: TrapTeam
        self._death_source: Any = None
        self._laugh_cooldown: float = 0.0
        self._gravity_cooldown: float = 0.0
        self._rewind_lock: float = 0.0
        self._shake_strength: float = 0.0
        self._shake_trauma: float = 0.0
        self._shake_time: float = 0.0
        self.camera_offset: Vec2 = Vec2(0.0, 0.0)
        self._grav_flash_alpha: float = 0.0
        self._grav_flash_surf: pygame.Surface | None = None
        self._grav_banner_text: str = ""
        self._grav_banner_visible: bool = False

        self._prev_hole_cols: list[int] = []
        self._prev_wall_cols: list[int] = []
        self._prev_spike_cols: list[int] = []
        self._last_zone_mode: str = ""
        self._recent_holes: list[list[int]] = []
        self._recent_walls: list[list[int]] = []
        self._recent_spikes: list[list[int]] = []
        self._recent_plats: list[list[int]] = []
        self._recent_stairs: list[list[int]] = []
        self._recent_reloc_cols: list[int] = []
        self._pending_button_spike_coords: list[list[int]] = []
        self._agent_assigned_traps: dict[AgentType, list[Any]] = {}
        self._stair_support_y: dict[int, float] = {}
        self._arena_candidates: dict[str, list[dict[str, Any]]] = {"holes": [], "walls": [], "spikes": []}
        self._dyn_floor_plans: dict[int, dict[str, Any]] = {}
        self._dyn_wall_plans: dict[int, dict[str, Any]] = {}
        self._dyn_spike_plans: dict[int, dict[str, Any]] = {}
        self._relocate_timer: float = 0.0
        self._baked_arena_surf: pygame.Surface | None = None
        self._baked_arena_dirty: bool = True
        self._shake_scratch_surf: pygame.Surface | None = None
        self._pending_timers: list[list[Any]] = []

        self.plan_collective_ambush(False)
        self.on_bot_player_toggled(self.game_state.bot_player_enabled)

    def _get_level_intensity(self) -> dict[str, float | int]:
        # scale trap counts, trigger range, telegraph speed, and platform/stair tempo by stage
        table: dict[int, dict[str, float | int]] = {
            1: {
                "holes": 2,
                "walls": 2,
                "spikes": 3,
                "range_mult": 1.00,
                "telegraph_mult": 1.00,
                "speed_mult": 1.00,
                "stair_cooldown": 1.65,
                "relocate_cooldown": 2.40,
                "relocate_far_dist": 340.0,
                "relocate_min_ahead": 135.0,
                "relocate_max_ahead": 290.0,
            },
            2: {
                "holes": 2,
                "walls": 2,
                "spikes": 4,
                "range_mult": 1.07,
                "telegraph_mult": 0.90,
                "speed_mult": 1.08,
                "stair_cooldown": 1.40,
                "relocate_cooldown": 1.95,
                "relocate_far_dist": 310.0,
                "relocate_min_ahead": 120.0,
                "relocate_max_ahead": 270.0,
            },
            3: {
                "holes": 3,
                "walls": 3,
                "spikes": 4,
                "range_mult": 1.14,
                "telegraph_mult": 0.82,
                "speed_mult": 1.16,
                "stair_cooldown": 1.18,
                "relocate_cooldown": 1.55,
                "relocate_far_dist": 285.0,
                "relocate_min_ahead": 110.0,
                "relocate_max_ahead": 250.0,
            },
            4: {
                "holes": 3,
                "walls": 3,
                "spikes": 5,
                "range_mult": 1.22,
                "telegraph_mult": 0.74,
                "speed_mult": 1.24,
                "stair_cooldown": 0.98,
                "relocate_cooldown": 1.25,
                "relocate_far_dist": 260.0,
                "relocate_min_ahead": 100.0,
                "relocate_max_ahead": 230.0,
            },
            5: {
                "holes": 4,
                "walls": 4,
                "spikes": 6,
                "range_mult": 1.26,
                "telegraph_mult": 0.71,
                "speed_mult": 1.28,
                "stair_cooldown": 0.90,
                "relocate_cooldown": 1.10,
                "relocate_far_dist": 250.0,
                "relocate_min_ahead": 96.0,
                "relocate_max_ahead": 220.0,
            },
            6: {
                "holes": 5,
                "walls": 4,
                "spikes": 6,
                "range_mult": 1.30,
                "telegraph_mult": 0.68,
                "speed_mult": 1.32,
                "stair_cooldown": 0.82,
                "relocate_cooldown": 0.98,
                "relocate_far_dist": 235.0,
                "relocate_min_ahead": 92.0,
                "relocate_max_ahead": 215.0,
            },
        }
        lvl = clampi(self.level_number, 1, 6)
        return table[lvl]

    def _ensure_trap_pools(self) -> None:
        intensity = self._get_level_intensity()
        while len(self._scene_dyn_floors) + len(self._pool_floors) < int(intensity["holes"]):
            fl = TrapFloor(audio=self.audio)
            fl.on_step_triggered.append(self._on_floor_step_triggered)
            self._pool_floors.append(fl)
            self.floors.append(fl)

        while len(self._scene_dyn_walls) + len(self._pool_walls) < int(intensity["walls"]):
            wl = TrapWall(audio=self.audio)
            self._pool_walls.append(wl)
            self.walls.append(wl)

        while len(self._scene_dyn_spikes) + len(self._pool_spikes) < int(intensity["spikes"]):
            sp = TrapSpike(audio=self.audio)
            self._pool_spikes.append(sp)
            self.spikes.append(sp)

        target_plats = 1 if self.level_number <= 2 else 2
        while len(self._pool_platforms) < target_plats:
            pl = TrapPlatform()
            self._pool_platforms.append(pl)
            self.platforms.append(pl)

        if not self._pool_stairs:
            st = TrapStairs(audio=self.audio)
            self._pool_stairs.append(st)
            self.stairs.append(st)

    def on_bot_player_toggled(self, enabled: bool) -> None:
        if enabled and hasattr(self, "team"):
            # Never mix a demonstration into the human response model.
            self.team.opponent = None
        self.player.bot_controlled = enabled
        if not enabled:
            self.player.set_bot_input(0.0, False, False, False)
        if enabled:
            if self.rl_policy is None:
                self.bot_player.set_path(self.verified_path_points)
            self.bot_player.reset()
            self.game_state.post_agent_feed("Bot Player", "Autonomous test runner ENGAGED!", (71, 224, 250))
        else:
            self.game_state.post_agent_feed(
                "Bot Player", "Manual explorer control restored.", (194, 209, 230)
            )

    def _get_all_dyn_floors(self) -> list[TrapFloor]:
        return [*self._scene_dyn_floors, *self._pool_floors]

    def _get_all_dyn_walls(self) -> list[TrapWall]:
        return [*self._scene_dyn_walls, *self._pool_walls]

    def _get_all_dyn_spikes(self) -> list[TrapSpike]:
        return [*self._scene_dyn_spikes, *self._pool_spikes]

    def _schedule(self, delay: float, fn: Callable[[], None]) -> None:
        self._pending_timers.append([delay, fn])

    def _attach_player_particle_callbacks(self) -> None:
        on_jump = getattr(self.player, "on_jump", None)
        if isinstance(on_jump, list):
            on_jump.append(self._on_player_jump_fx)
        on_land = getattr(self.player, "on_land", None)
        if isinstance(on_land, list):
            on_land.append(self._on_player_land_fx)
        on_dash = getattr(self.player, "on_dash", None)
        if isinstance(on_dash, list):
            on_dash.append(self._on_player_dash_fx)

    def _on_player_jump_fx(self, pos: Vec2, g_dir: int) -> None:
        self.team.observe("jumps", pos)
        if self.team.opponent:
            self.team.opponent.respond("jump", self._sim_time)
        if self.vault_fx:
            self.vault_fx.jump(pos, g_dir, self.player.velocity.x)
        if self.particles is not None:
            self.particles.emit_dust(pos, gravity_dir=g_dir, count=6)

    def _on_player_land_fx(self, pos: Vec2, g_dir: int, impact_speed: float) -> None:
        self.team.observe("landings", pos)
        if self.vault_fx:
            self.vault_fx.land(pos, g_dir, impact_speed)
        if self.particles is not None:
            count = 8 if abs(impact_speed) > 360.0 else 5
            self.particles.emit_dust(pos, gravity_dir=g_dir, count=count)

    def _on_player_dash_fx(self, pos: Vec2, direction: int) -> None:
        self.team.observe("dashes", pos)
        if self.team.opponent:
            self.team.opponent.respond("dash", self._sim_time)
        if self.vault_fx:
            self.vault_fx.start_dash(pos, direction, self.player.gravity_dir)
        if self.particles is not None:
            self.particles.emit_dash(pos, direction, count=8)

    def _make_astar_cache_key(
        self,
        holes: list[dict[str, Any]],
        walls: list[dict[str, Any]],
        spikes: list[dict[str, Any]],
        origin: Vec2,
        extra_rects: list[RectF],
    ) -> tuple[Any, ...]:
        holes_sig = tuple(sorted((int(h["col"]), int(h["row"]), int(h["width"])) for h in holes))
        walls_sig = tuple(
            sorted(
                (
                    round(float(w["rect_idle"].x)),
                    round(float(w["rect_idle"].y)),
                    round(float(w["rect_shifted"].x)),
                    round(float(w["rect_shifted"].y)),
                )
                for w in walls
            )
        )
        spikes_sig = tuple(
            sorted(
                (
                    round(float(s["rect"].x)),
                    round(float(s["rect"].y)),
                    round(float(s["rect"].w)),
                    round(float(s["rect"].h)),
                )
                for s in spikes
            )
        )
        extra_sig = tuple(
            sorted(
                (round(r.x / 8.0), round(r.y / 8.0), round(r.w / 8.0), round(r.h / 8.0))
                for r in extra_rects
            )
        )
        origin_cell = (int(math.floor(origin.x / TILE_SIZE)), int(math.floor(origin.y / TILE_SIZE)))
        return (holes_sig, walls_sig, spikes_sig, origin_cell, extra_sig)

    def _cached_find_solvable_path(
        self,
        holes: list[dict[str, Any]],
        walls: list[dict[str, Any]],
        spikes: list[dict[str, Any]],
        origin: Vec2,
        extra_rects: list[RectF],
        ttl: float = 1.25,
    ) -> dict[str, Any] | None:
        key = self._make_astar_cache_key(holes, walls, spikes, origin, extra_rects)
        cached = self._astar_cache.get(key)
        if cached is not None and (self._sim_time - cached[0]) <= ttl:
            return cached[1]
        if self._astar_checks_this_frame >= 1:
            return None
        self._astar_checks_this_frame += 1
        result = LevelSolvabilityChecker.find_solvable_path(
            self._base_solid_cells,
            holes,
            walls,
            spikes,
            origin,
            self._goal_positions,
            self.gravity_on_laugh,
            extra_rects,
        )
        if len(self._astar_cache) >= 48:
            cutoff = self._sim_time - ttl
            self._astar_cache = {k: v for k, v in self._astar_cache.items() if v[0] >= cutoff}
            if len(self._astar_cache) >= 48:
                oldest_key = min(self._astar_cache, key=lambda k: self._astar_cache[k][0])
                self._astar_cache.pop(oldest_key, None)
        self._astar_cache[key] = (self._sim_time, result)
        return result

    # ------------------------------------------------------------------
    # COLLECTIVE AGENT NEGOTIATION + PER-DECISION SOLVABILITY GATE
    # ------------------------------------------------------------------
    def plan_collective_ambush(self, from_respawn: bool) -> None:
        self._live_solid_cells = set(self._base_solid_cells)
        self._baked_arena_dirty = True
        self._astar_cache.clear()

        strategies = ["Vault-Into-Spike", "Pit-Bait Ambush", "Crossfire Pinch", "Split-Zone Trap"]
        prev_sig = str(self.game_state.last_plan_signatures.get(self.level_number, ""))
        prev_strat_idx = -1
        if prev_sig:
            prev_strat_idx = int(prev_sig.split("|")[0])
        strat_choices = [i for i in range(len(strategies)) if i != prev_strat_idx]
        chosen_strat = self.rng.choice(strat_choices)
        opponent = None
        if not self.assets.headless and self.rl_policy is None and not self.game_state.bot_player_enabled:
            previous = self.game_state.ai_memory.get(str(self.level_number), {})
            opponent = Opponent(previous.get("opponent"))
            chosen_strat = opponent.choose(strat_choices, chosen_strat)
        self._tactic_profile = chosen_strat % 3
        self._strategy_name = strategies[chosen_strat]

        if "|" in prev_sig:
            self._decode_prev_cols(prev_sig)

        level_mem = AdaptiveAIBrain.ensure_level_memory(
            self.game_state.ai_memory, self.level_number, self.rng
        )
        recent = level_mem["recent_plans"]
        if not self._recent_holes and recent.get("holes"):
            self._recent_holes = [list(p) for p in recent["holes"]]
        if not self._recent_walls and recent.get("walls"):
            self._recent_walls = [list(p) for p in recent["walls"]]
        if not self._recent_spikes and recent.get("spikes"):
            self._recent_spikes = [list(p) for p in recent["spikes"]]
        if not self._recent_plats and recent.get("plats"):
            self._recent_plats = [list(p) for p in recent["plats"]]
        if not self._recent_stairs and recent.get("stairs"):
            self._recent_stairs = [list(p) for p in recent["stairs"]]

        zone_choices = [m for m in ("early", "mid", "spread", "upper") if m != self._last_zone_mode]
        zone_mode = self.rng.choice(zone_choices)
        self._last_zone_mode = zone_mode

        spawn_pos = self.player.spawn_position
        candidates = self._scan_arena_candidates(spawn_pos)
        self._arena_candidates = candidates

        plan_holes: list[dict[str, Any]] = []
        for bf in self._button_floors:
            hc = max(1, min(COLS - 2, int(round((bf.position.x - float(bf.width_tiles) * 20.0) / TILE_SIZE))))
            hr = max(1, min(ROWS - 1, int(round((bf.position.y - 20.0) / TILE_SIZE))))
            plan_holes.append(
                {
                    "col": hc,
                    "row": hr,
                    "width": bf.width_tiles,
                    "carve": False,
                    "button": True,
                    "pos": bf.position,
                    "group_id": bf.group_id,
                    "role": "button",
                }
            )

        plan_walls: list[dict[str, Any]] = [
            self._make_wall_plan_dict(
                bw.home_position,
                bw.move_offset,
                bw.width_tiles,
                bw.height_tiles,
                bw.group_id,
                "button",
                bw.trigger_range,
                bw.telegraph_time,
                bw.auto_return_delay,
                True,
            )
            for bw in self._button_walls
        ]

        plan_spikes: list[dict[str, Any]] = []
        self._pending_button_spike_coords = []
        for bs in self._button_spikes:
            if bs.always_extended:
                plan_spikes.append(
                    self._make_spike_plan_dict(
                        bs.position,
                        bs.direction,
                        bs.span_tiles,
                        bs.group_id,
                        bs.role,
                        bs.trigger_range,
                        bs.telegraph_time,
                        True,
                        True,
                    )
                )

        # Dynamically relocate non-always_extended button spikes across valid spots
        for bs in self._button_spikes:
            if bs.always_extended:
                continue
            home_pos, orig_dir, orig_span, orig_trig, orig_tel = self._button_spike_homes.get(
                id(bs),
                (
                    bs.position,
                    int(bs.direction),
                    int(bs.span_tiles),
                    float(bs.trigger_range),
                    float(bs.telegraph_time),
                ),
            )
            btn_cands: list[tuple[float, dict[str, Any]]] = []
            for raw in candidates["spikes"]:
                if int(raw["span"]) != orig_span and int(raw["span"]) != 1:
                    continue
                b_pos: Vec2 = raw["pos"]
                b_col = int(raw["col"])
                b_row = int(math.floor(b_pos.y / TILE_SIZE))
                sc = self.rng.uniform(0.0, 6.5)
                if abs(b_pos.y - home_pos.y) <= 180.0:
                    sc += 2.2
                sc += self._recency_penalty(b_col, b_row, self._recent_spikes, col_radius=1)
                for pc in self._pending_button_spike_coords:
                    if abs(b_col - pc[0]) <= 1 and abs(b_row - pc[1]) <= 1:
                        sc -= 10.0
                btn_cands.append((sc, raw))
            btn_cands.sort(key=lambda item: item[0], reverse=True)

            placed = False
            attempts = 0
            for _, cand in btn_cands:
                if attempts >= 24:
                    break
                if self._spike_overlaps_invalid(cand, plan_holes, plan_walls, plan_spikes):
                    continue
                if any(prev["pos"].distance_to(cand["pos"]) < 100.0 for prev in plan_spikes):
                    continue
                attempts += 1
                sp_dict = self._make_spike_plan_dict(
                    cand["pos"],
                    int(cand["dir"]),
                    int(cand["span"]),
                    bs.group_id,
                    "button",
                    orig_trig,
                    orig_tel,
                    False,
                    True,
                    int(cand["col"]),
                )
                plan_spikes.append(sp_dict)
                if LevelSolvabilityChecker.is_level_solvable(
                    self._base_solid_cells,
                    plan_holes,
                    plan_walls,
                    plan_spikes,
                    spawn_pos,
                    self._goal_positions,
                    self.gravity_on_laugh,
                ):
                    bs.configure_and_reset(
                        cand["pos"],
                        int(cand["dir"]),
                        int(cand["span"]),
                        bs.group_id,
                        "button",
                        orig_trig,
                        orig_tel,
                        False,
                    )
                    b_row = int(math.floor(cand["pos"].y / TILE_SIZE))
                    self._pending_button_spike_coords.append([int(cand["col"]), b_row])
                    placed = True
                    break
                plan_spikes.pop()

            if not placed:
                bs.configure_and_reset(
                    home_pos, orig_dir, orig_span, bs.group_id, "button", orig_trig, orig_tel, False
                )
                plan_spikes.append(
                    self._make_spike_plan_dict(
                        home_pos, orig_dir, orig_span, bs.group_id, "button", orig_trig, orig_tel, False, True
                    )
                )

        rejected_count = 0
        hole_picks: list[dict[str, Any]] = []
        wall_picks: list[dict[str, Any]] = []
        spike_picks: list[dict[str, Any]] = []
        hole_focus = Vec2(0.0, 0.0)
        wall_focus = Vec2(0.0, 0.0)

        # Round 1: HoleAgent (start with 1 hole spread across the arena; pool unlocks more dynamically)
        hole_target_count = min(1, len(self._get_all_dyn_floors()))
        hole_cands = [dict(c) for c in candidates["holes"]]
        self.rng.shuffle(hole_cands)
        self._sort_hole_candidates(hole_cands, hole_picks, spawn_pos, zone_mode)
        hole_attempts = 0
        for h_cand in hole_cands:
            if len(hole_picks) >= hole_target_count or hole_attempts >= 28:
                break
            if self._hole_overlaps_invalid(h_cand, plan_holes, plan_walls, plan_spikes):
                continue
            if hole_picks and abs(h_cand["pos"].x - hole_picks[0]["pos"].x) < 160.0:
                continue
            hole_attempts += 1
            plan_holes.append(h_cand)
            if LevelSolvabilityChecker.is_level_solvable(
                self._base_solid_cells,
                plan_holes,
                plan_walls,
                plan_spikes,
                spawn_pos,
                self._goal_positions,
                self.gravity_on_laugh,
            ):
                h_cand["group_id"] = "combo_a" if not hole_picks else "combo_b"
                h_cand["role"] = "primary" if (chosen_strat != 2 or not hole_picks) else "decoy"
                hole_picks.append(h_cand)
                if len(hole_picks) == 1:
                    hole_focus = h_cand["pos"]
            else:
                plan_holes.pop()
                rejected_count += 1

        # Round 2: WallAgent (start with 1 wall spread across the arena; pool unlocks more dynamically)
        wall_target_count = min(1, len(self._get_all_dyn_walls()))
        wall_cands = [dict(c) for c in candidates["walls"]]
        self.rng.shuffle(wall_cands)
        self._sort_wall_candidates(wall_cands, hole_focus, wall_picks, chosen_strat, spawn_pos, zone_mode)
        wall_attempts = 0
        for w_cand in wall_cands:
            if len(wall_picks) >= wall_target_count or wall_attempts >= 28:
                break
            if self._wall_overlaps_holes_or_walls(w_cand, plan_holes, plan_walls, plan_spikes):
                continue
            if wall_picks and abs(w_cand["pos"].x - wall_picks[0]["pos"].x) < 200.0:
                continue
            wall_attempts += 1

            gid = "combo_a" if not wall_picks else "combo_b"
            w_role = "primary"
            if (
                hole_focus != Vec2(0.0, 0.0)
                and abs(w_cand["pos"].x - hole_focus.x) < 190.0
                and not wall_picks
            ):
                gid = "combo_a"
                w_role = "followup" if chosen_strat == 1 else "primary"
            w_cand["group_id"] = gid
            w_cand["role"] = w_role

            plan_walls.append(w_cand)
            if LevelSolvabilityChecker.is_level_solvable(
                self._base_solid_cells,
                plan_holes,
                plan_walls,
                plan_spikes,
                spawn_pos,
                self._goal_positions,
                self.gravity_on_laugh,
            ):
                wall_picks.append(w_cand)
                if len(wall_picks) == 1:
                    wall_focus = w_cand["pos"]
            else:
                plan_walls.pop()
                rejected_count += 1

        # Round 3: SpikeAgent (start with 1-2 spikes spread across the arena; pool unlocks more dynamically)
        init_spikes = 1 if self.level_number <= 1 else 2
        spike_target_count = min(init_spikes, len(self._get_all_dyn_spikes()))
        spike_cands = [dict(c) for c in candidates["spikes"]]
        self.rng.shuffle(spike_cands)
        for s_idx in range(spike_target_count):
            self._sort_spike_candidates(
                spike_cands, hole_focus, wall_focus, spike_picks, chosen_strat, s_idx, spawn_pos, zone_mode
            )
            spike_attempts = 0
            for s_cand in spike_cands:
                if spike_attempts >= 22:
                    break
                if self._spike_overlaps_invalid(s_cand, plan_holes, plan_walls, plan_spikes):
                    continue
                if any(prev_s["pos"].distance_to(s_cand["pos"]) < 110.0 for prev_s in spike_picks):
                    continue
                spike_attempts += 1

                s_gid = "combo_a" if s_idx == 0 else ("combo_b" if s_idx == 1 else "ambush_c")
                s_role = "primary"
                if (
                    s_idx == 0
                    and wall_focus != Vec2(0.0, 0.0)
                    and abs(s_cand["pos"].x - wall_focus.x) < 190.0
                ):
                    s_role = "followup" if chosen_strat == 0 else "primary"
                elif s_idx == 2:
                    s_role = "decoy"

                s_cand["group_id"] = s_gid
                s_cand["role"] = s_role
                s_cand["telegraph"] = 0.24 if (self._tactic_profile == 1 and s_role == "decoy") else 0.29

                plan_spikes.append(s_cand)
                if LevelSolvabilityChecker.is_level_solvable(
                    self._base_solid_cells,
                    plan_holes,
                    plan_walls,
                    plan_spikes,
                    spawn_pos,
                    self._goal_positions,
                    self.gravity_on_laugh,
                ):
                    spike_picks.append(s_cand)
                    break
                plan_spikes.pop()
                rejected_count += 1

        self._active_plan_holes = list(plan_holes)
        self._active_plan_walls = list(plan_walls)
        self._active_plan_spikes = list(plan_spikes)
        self._apply_verified_plan(
            hole_picks, wall_picks, spike_picks, from_respawn, chosen_strat, rejected_count
        )
        self.team.opponent = opponent

    def _apply_verified_plan(
        self,
        hole_picks: list[dict[str, Any]],
        wall_picks: list[dict[str, Any]],
        spike_picks: list[dict[str, Any]],
        from_respawn: bool,
        chosen_strat: int,
        rejected_count: int,
    ) -> None:
        level_mem = AdaptiveAIBrain.ensure_level_memory(
            self.game_state.ai_memory, self.level_number, self.rng
        )
        level_mem["total_attempts"] = int(level_mem.get("total_attempts", 0)) + 1
        self._active_spike_arm = AdaptiveAIBrain.select_spike_arm(level_mem, self.rng)
        self._active_wall_genome = AdaptiveAIBrain.get_active_wall_genome(level_mem)
        if from_respawn and hasattr(self, "team"):
            self.team.begin_attempt(level_mem["team"])
        else:
            self.team = TrapTeam(level_mem["team"])
        self._death_source = None
        self._attempt_spike_pressures = 0
        self._attempt_wall_pressures = 0
        self._spike_pressured_ids.clear()
        self._wall_pressured_ids.clear()
        self._coord_vetoed += rejected_count
        self._coord_approved += len(hole_picks) + len(wall_picks) + len(spike_picks)

        intensity = self._get_level_intensity()
        lvl_range_mult = float(intensity["range_mult"])
        lvl_tel_mult = float(intensity["telegraph_mult"])

        # 1. Floors & carved solid tiles
        dyn_floors = self._get_all_dyn_floors()
        self._prev_hole_cols.clear()
        self._dyn_floor_plans.clear()
        for i, fl in enumerate(dyn_floors):
            if i < len(hole_picks):
                h = hole_picks[i]
                self._dyn_floor_plans[id(fl)] = h
                fl.visible = True
                depth = 1
                if h.get("carve", False):
                    max_depth = 1
                    for dc in range(int(h["width"])):
                        cc = int(h["col"]) + dc
                        rr = int(h["row"])
                        col_depth = 0
                        while rr < ROWS and (cc, rr) in self._base_solid_cells:
                            self._live_solid_cells.discard((cc, rr))
                            rr += 1
                            col_depth += 1
                        max_depth = max(max_depth, col_depth)
                    depth = max_depth
                step_trig = (self._tactic_profile != 2) if h["role"] == "decoy" else True
                fl.configure_and_reset(
                    h["pos"],
                    int(h["width"]),
                    str(h["group_id"]),
                    str(h["role"]),
                    95.0 * lvl_range_mult,
                    clamp(0.27 * lvl_tel_mult, 0.16, 0.30),
                    step_trig,
                    depth,
                )
                self._prev_hole_cols.append(int(h["col"]))
            else:
                fl.visible = False
                fl.configure_and_reset(Vec2(-400.0, -400.0), 1, "unused", "decoy", 0.0, 0.3, False, 1)

        # 2. Walls (modulated by GA genome + level intensity)
        dyn_walls = self._get_all_dyn_walls()
        self._prev_wall_cols.clear()
        self._dyn_wall_plans.clear()
        ga_range_mult = float(self._active_wall_genome.get("range_mult", 1.0))
        ga_tel_scale = float(self._active_wall_genome.get("telegraph_scale", 1.0))
        for i, wl in enumerate(dyn_walls):
            if i < len(wall_picks):
                w = wall_picks[i]
                self._dyn_wall_plans[id(wl)] = w
                wl.visible = True
                wl.configure_and_reset(
                    w["pos"],
                    w["move_offset"],
                    int(w["w_tiles"]),
                    int(w["h_tiles"]),
                    str(w["group_id"]),
                    str(w["role"]),
                    clamp(float(w["trigger_range"]) * ga_range_mult * lvl_range_mult, 105.0, 260.0),
                    clamp(float(w["telegraph"]) * ga_tel_scale * lvl_tel_mult, 0.15, 0.34),
                    0.0,
                )
                self._prev_wall_cols.append(int(w["col"]))
            else:
                wl.visible = False
                wl.configure_and_reset(
                    Vec2(-400.0, -400.0), Vec2(0.0, 0.0), 1, 1, "unused", "decoy", 0.0, 0.3, 0.0
                )

        # 3. Spikes (modulated by Thompson Sampling arm + level intensity)
        dyn_spikes = self._get_all_dyn_spikes()
        self._prev_spike_cols.clear()
        self._dyn_spike_plans.clear()
        ts_range_mult = float(self._active_spike_arm.get("range_mult", 1.0))
        ts_tel_mult = float(self._active_spike_arm.get("telegraph_mult", 1.0))
        for i, sp in enumerate(dyn_spikes):
            if i < len(spike_picks):
                s = spike_picks[i]
                self._dyn_spike_plans[id(sp)] = s
                sp.visible = True
                sp.configure_and_reset(
                    s["pos"],
                    int(s["dir"]),
                    int(s["span"]),
                    str(s["group_id"]),
                    str(s["role"]),
                    clamp(float(s["trigger_range"]) * ts_range_mult * lvl_range_mult, 92.0, 225.0),
                    clamp(float(s.get("telegraph", 0.28)) * ts_tel_mult * lvl_tel_mult, 0.15, 0.34),
                    False,
                )
                self._prev_spike_cols.append(int(s["col"]))
            else:
                sp.visible = False
                sp.configure_and_reset(Vec2(-400.0, -400.0), 0, 1, "unused", "decoy", 0.0, 0.3, False)

        # 4. Adaptive Moving Platforms & Stairs
        self._place_adaptive_platforms_and_stairs()

        # 5. Compute verified A* solvable path
        spawn_pos = self.player.spawn_position
        extra_rects = self._collect_platform_and_stair_rects()
        path_res = LevelSolvabilityChecker.find_solvable_path(
            self._base_solid_cells,
            self._active_plan_holes,
            self._active_plan_walls,
            self._active_plan_spikes,
            spawn_pos,
            self._goal_positions,
            self.gravity_on_laugh,
            extra_rects,
        )
        self._path_verified = bool(path_res["solvable"])
        self.verified_path_points = list(path_res["path_points"])
        self._verified_inverted_path_points = list(path_res.get("inverted_path_points", []))
        self._last_verify_ms = float(path_res["elapsed_ms"])
        self.predictor.reset(self.player.position)
        if self.rl_policy is None:
            self.bot_player.set_path(self.verified_path_points)
        self.bot_player.reset()

        self.game_state.last_plan_signatures[self.level_number] = "%d|%s|%s|%s" % (
            chosen_strat,
            ",".join(str(c) for c in self._prev_hole_cols),
            ",".join(str(c) for c in self._prev_wall_cols),
            ",".join(str(c) for c in self._prev_spike_cols),
        )

        # Persist rolling placement history across attempts & restarts
        for h in hole_picks:
            self._recent_holes.append([int(h["col"]), int(h["row"])])
        for w in wall_picks:
            self._recent_walls.append([int(w["col"]), int(math.floor(w["pos"].y / TILE_SIZE))])
        for s in spike_picks:
            self._recent_spikes.append([int(s["col"]), int(math.floor(s["pos"].y / TILE_SIZE))])
        for bcoord in self._pending_button_spike_coords:
            self._recent_spikes.append(list(bcoord))
        self._pending_button_spike_coords = []

        self._recent_holes = self._recent_holes[-RECENT_PLAN_HISTORY_CAP:]
        self._recent_walls = self._recent_walls[-RECENT_PLAN_HISTORY_CAP:]
        self._recent_spikes = self._recent_spikes[-RECENT_PLAN_HISTORY_CAP:]
        self._recent_plats = self._recent_plats[-RECENT_PLAN_HISTORY_CAP:]
        self._recent_stairs = self._recent_stairs[-RECENT_PLAN_HISTORY_CAP:]
        level_mem["recent_plans"] = {
            "holes": [list(p) for p in self._recent_holes],
            "walls": [list(p) for p in self._recent_walls],
            "spikes": [list(p) for p in self._recent_spikes],
            "plats": [list(p) for p in self._recent_plats],
            "stairs": [list(p) for p in self._recent_stairs],
        }

        # 6. Assigned traps & agent relocation
        self._agent_assigned_traps = {
            AgentType.HOLE: dyn_floors[: len(hole_picks)],
            AgentType.WALL: dyn_walls[: len(wall_picks)],
            AgentType.SPIKE: dyn_spikes[: len(spike_picks)],
        }
        self._relocate_agents_to_plan(hole_picks, wall_picks, spike_picks, from_respawn)

        if self.tactic_announcement:
            arm_name = self._active_spike_arm.get("name", "Ambush")
            msg = f"Plan: {self._strategy_name} — {arm_name} spikes & path verified!"
            if self.gravity_on_laugh:
                msg = f"{self._strategy_name} — Laughs flip GRAVITY!"
            elif rejected_count > 0:
                msg = f"{self._strategy_name} — {rejected_count} unfair traps vetoed!"
            accent = (214, 107, 245) if self.gravity_on_laugh else (242, 107, 87)
            self.game_state.post_agent_feed("Trap Squad", msg, accent)

    def _rect_hits_base_solids(self, box: RectF) -> bool:
        c0 = clampi(int(math.floor(box.x / TILE_SIZE)), 0, COLS - 1)
        c1 = clampi(int(math.floor((box.x + box.w - 0.1) / TILE_SIZE)), 0, COLS - 1)
        r0 = clampi(int(math.floor(box.y / TILE_SIZE)), 0, ROWS - 1)
        r1 = clampi(int(math.floor((box.y + box.h - 0.1) / TILE_SIZE)), 0, ROWS - 1)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (c, r) in self._base_solid_cells:
                    return True
        return False

    def _get_base_surfaces(self) -> list[dict[str, Any]]:
        # build solid set excluding collapsing holes so supports stay reliable
        safe_solid = LevelSolvabilityChecker._build_effective_solid(
            self._base_solid_cells, self._active_plan_holes
        )
        blocked_rects: list[RectF] = []
        for s in self._active_plan_spikes:
            blocked_rects.append(s["rect"])
        for w in self._active_plan_walls:
            blocked_rects.append(w["rect_idle"])

        surfaces: list[dict[str, Any]] = []
        for r in range(2, ROWS - 1):
            c = 1
            while c <= COLS - 2:
                standable = (
                    (c, r) in safe_solid
                    and (c, r - 1) not in self._base_solid_cells
                    and (c, r - 2) not in self._base_solid_cells
                )
                if standable:
                    tile_feet_box = RectF(float(c) * TILE_SIZE + 8.0, float(r) * TILE_SIZE - 26.0, 24.0, 26.0)
                    for br in blocked_rects:
                        if br.intersects(tile_feet_box):
                            standable = False
                            break
                if not standable:
                    c += 1
                    continue
                c_start = c
                while c <= COLS - 2:
                    ok = (
                        (c, r) in safe_solid
                        and (c, r - 1) not in self._base_solid_cells
                        and (c, r - 2) not in self._base_solid_cells
                    )
                    if ok:
                        tile_feet_box = RectF(
                            float(c) * TILE_SIZE + 8.0, float(r) * TILE_SIZE - 26.0, 24.0, 26.0
                        )
                        for br in blocked_rects:
                            if br.intersects(tile_feet_box):
                                ok = False
                                break
                    if not ok:
                        break
                    c += 1
                surfaces.append(
                    {
                        "lx": float(c_start) * TILE_SIZE,
                        "rx": float(c) * TILE_SIZE,
                        "y": float(r) * TILE_SIZE,
                        "is_base": True,
                    }
                )
        # include idle dynamic wall tops since players can jump onto them
        for w in self._active_plan_walls:
            wr: RectF = w["rect_idle"]
            head_box = RectF(wr.x + 2.0, wr.y - 48.0, wr.w - 4.0, 46.0)
            if wr.y >= 120.0 and not self._rect_hits_base_solids(head_box):
                surfaces.append({"lx": wr.x, "rx": wr.right, "y": wr.y, "is_base": False})
        return surfaces

    def _can_jump_between(self, src: dict[str, Any], dst: dict[str, Any]) -> bool:
        climb = float(src["y"]) - float(dst["y"])
        if climb > 102.0:
            return False

        slx = float(src["lx"])
        srx = float(src["rx"])
        dlx = float(dst["lx"])
        drx = float(dst["rx"])
        dx = max(0.0, max(dlx - srx, slx - drx))
        max_gap = 165.0 if climb > 16.0 else 215.0
        if dx > max_gap:
            return False

        # make sure the player can step out from under a higher ledge before jumping up
        if climb > 16.0 and dx == 0.0:
            left_exposed = (dlx - 14.0) - slx
            right_exposed = srx - (drx + 14.0)
            if left_exposed < 22.0 and right_exposed < 22.0:
                return False

        # check no solid wall/ceiling blocks the upper arc between closest points
        src_x = clamp((dlx + drx) * 0.5, slx + 10.0, max(slx + 10.0, srx - 10.0))
        dst_x = clamp(src_x, dlx + 10.0, max(dlx + 10.0, drx - 10.0))
        mid_x = (src_x + dst_x) * 0.5
        arc_top = min(float(src["y"]), float(dst["y"])) - 38.0
        arc_bot = min(float(src["y"]), float(dst["y"])) - 12.0
        if abs(dst_x - src_x) > 12.0 and arc_bot > arc_top:
            mid_probe = RectF(mid_x - 8.0, arc_top, 16.0, arc_bot - arc_top)
            if self._rect_hits_base_solids(mid_probe):
                return False
        return True

    def _compute_reachable_surfaces(
        self, surfaces: list[dict[str, Any]], spawn_pos: Vec2
    ) -> list[bool]:
        n = len(surfaces)
        reachable = [False] * n
        queue: list[int] = []

        best_start = -1
        best_dist = 1e9
        for i, s in enumerate(surfaces):
            if not s["is_base"]:
                continue
            cx = clamp(spawn_pos.x, float(s["lx"]), float(s["rx"]))
            d = abs(cx - spawn_pos.x) + abs(float(s["y"]) - spawn_pos.y) * 2.0
            if abs(float(s["y"]) - spawn_pos.y) <= 20.0 and d < best_dist:
                best_dist = d
                best_start = i

        if best_start >= 0:
            reachable[best_start] = True
            queue.append(best_start)

        head = 0
        while head < len(queue):
            cur = queue[head]
            head += 1
            for nxt in range(n):
                if not reachable[nxt] and self._can_jump_between(surfaces[cur], surfaces[nxt]):
                    reachable[nxt] = True
                    queue.append(nxt)
        return reachable

    def _is_gear_reachable_from_surface(self, gear_pos: Vec2, surf: dict[str, Any]) -> bool:
        sy = float(surf["y"])
        slx = float(surf["lx"])
        srx = float(surf["rx"])
        dy = sy - gear_pos.y
        if dy < -28.0 or dy > 135.0:
            return False
        dx = max(0.0, max(slx - gear_pos.x, gear_pos.x - srx))
        if dx > 115.0:
            return False
        near_x = clamp(gear_pos.x, slx + 6.0, max(slx + 6.0, srx - 6.0))
        mid_x = (near_x + gear_pos.x) * 0.5
        mid_y = (sy - 20.0 + gear_pos.y) * 0.5
        if self._rect_hits_base_solids(RectF(mid_x - 6.0, mid_y - 6.0, 12.0, 12.0)):
            return False
        return True

    def _compute_gear_reachability(
        self, surfaces: list[dict[str, Any]], reachable: list[bool]
    ) -> list[bool]:
        out: list[bool] = []
        for gear in self.golden_gears:
            ok = False
            for i, s in enumerate(surfaces):
                if reachable[i] and self._is_gear_reachable_from_surface(gear.position, s):
                    ok = True
                    break
            out.append(ok)
        return out

    def _is_rect_clear_for_dynamic(
        self,
        rect: RectF,
        below_clear: float,
        placed_rects: list[RectF],
    ) -> bool:
        if rect.left < 60.0 or rect.right > 1220.0 or rect.top < 110.0 or rect.bottom > 600.0:
            return False

        # side & body clearance so player can always jump around the platform/stair
        side_box = RectF(rect.x - 20.0, rect.y - 10.0, rect.w + 40.0, rect.h + 20.0)
        if self._rect_hits_base_solids(side_box):
            return False

        # headroom above so player can stand and jump off cleanly
        above_box = RectF(rect.x - 4.0, rect.y - 56.0, rect.w + 8.0, 56.0)
        if self._rect_hits_base_solids(above_box):
            return False

        # clearance underneath so player can walk/run under without getting blocked
        below_box = RectF(rect.x - 4.0, rect.bottom, rect.w + 8.0, below_clear)
        if self._rect_hits_base_solids(below_box):
            return False

        # keep clear of dynamic walls (idle and shifted) and spikes
        for w in self._active_plan_walls:
            for wr in (w["rect_idle"], w["rect_shifted"]):
                padded_w = RectF(wr.x - 22.0, wr.y - 50.0, wr.w + 44.0, wr.h + 100.0)
                if rect.intersects(padded_w):
                    return False

        for s in self._active_plan_spikes:
            sr = s["rect"]
            padded_s = RectF(sr.x - 18.0, sr.y - 48.0, sr.w + 36.0, sr.h + 96.0)
            if rect.intersects(padded_s):
                return False

        # keep clear of spawn, exit portals, and helper npcs
        sp = self.player.spawn_position
        if rect.intersects(RectF(sp.x - 64.0, sp.y - 115.0, 128.0, 125.0)):
            return False

        for gp in self._goal_positions:
            if rect.intersects(RectF(gp.x - 48.0, gp.y - 84.0, 96.0, 96.0)):
                return False

        for npc in self.helper_npcs:
            np_pos = npc.position
            if rect.intersects(RectF(np_pos.x - 48.0, np_pos.y - 72.0, 96.0, 84.0)):
                return False

        # never sit on top of a gear or right above it blocking an upward jump
        for gear in self.golden_gears:
            gp = gear.position
            if rect.intersects(RectF(gp.x - 24.0, gp.y - 24.0, 48.0, 48.0)):
                return False
            if rect.intersects(RectF(gp.x - 22.0, gp.y - 66.0, 44.0, 66.0)):
                return False

        # keep clear of already placed platforms and stairs
        for other in placed_rects:
            padded_o = RectF(other.x - 20.0, other.y - 54.0, other.w + 40.0, other.h + 108.0)
            if rect.intersects(padded_o):
                return False

        return True

    def _score_candidate_surfaces(
        self,
        cand_surfs: list[dict[str, Any]],
        surfaces: list[dict[str, Any]],
        reachable: list[bool],
        gear_reached: list[bool],
        highest_top_y: float,
        require_first_reachable: bool = False,
    ) -> tuple[float, float]:
        # find supporting surface with easiest climb onto the candidate
        best_support_y = -1.0
        best_climb = 999.0
        entry_indices = [0] if require_first_reachable else list(range(len(cand_surfs)))
        for idx in entry_indices:
            cs = cand_surfs[idx]
            for i, s in enumerate(surfaces):
                if not reachable[i]:
                    continue
                if self._can_jump_between(s, cs):
                    # ensure even the highest patrol point stays within jump reach
                    if float(s["y"]) - highest_top_y <= 102.0:
                        climb = float(s["y"]) - float(cs["y"])
                        if climb < best_climb:
                            best_climb = climb
                            best_support_y = float(s["y"])

        if best_support_y < 0.0:
            return (-1.0, -1.0)

        utility = 0.0
        unlocked_ledges: list[int] = []

        # 1. check if candidate unlocks unreachable upper solid ledges
        for j, s in enumerate(surfaces):
            if not reachable[j] and s["is_base"]:
                for cs in cand_surfs:
                    if self._can_jump_between(cs, s):
                        utility += 150.0
                        unlocked_ledges.append(j)
                        break
            elif s["is_base"] and float(s["y"]) <= 460.0:
                for cs in cand_surfs:
                    if self._can_jump_between(cs, s):
                        utility += 35.0
                        break

        # 2. check if candidate directly (or via unlocked ledge) unlocks unreachable gears
        for k, gear in enumerate(self.golden_gears):
            gp = gear.position
            reaches_now = False
            for cs in cand_surfs:
                if self._is_gear_reachable_from_surface(gp, cs):
                    reaches_now = True
                    break
            if not reaches_now:
                for j in unlocked_ledges:
                    if self._is_gear_reachable_from_surface(gp, surfaces[j]):
                        reaches_now = True
                        break
            if reaches_now:
                if not gear_reached[k]:
                    utility += 130.0
                elif gp.y < 540.0:
                    utility += 45.0

        # 3. reward 2-step stepping stones climbing toward unreachable ledges or high gears
        if utility < 80.0:
            for j, s in enumerate(surfaces):
                if not reachable[j] and s["is_base"]:
                    sy = float(s["y"])
                    scx = (float(s["lx"]) + float(s["rx"])) * 0.5
                    for cs in cand_surfs:
                        cy = float(cs["y"])
                        ccx = (float(cs["lx"]) + float(cs["rx"])) * 0.5
                        if (
                            best_support_y - cy >= 45.0
                            and 15.0 <= cy - sy <= 135.0
                            and abs(ccx - scx) <= 220.0
                        ):
                            utility += 65.0
                            break

            for k, gear in enumerate(self.golden_gears):
                if not gear_reached[k]:
                    gp = gear.position
                    for cs in cand_surfs:
                        cy = float(cs["y"])
                        ccx = (float(cs["lx"]) + float(cs["rx"])) * 0.5
                        if (
                            best_support_y - cy >= 45.0
                            and 15.0 <= cy - gp.y <= 145.0
                            and abs(ccx - gp.x) <= 200.0
                        ):
                            utility += 55.0
                            break

        if utility <= 0.0:
            return (-1.0, -1.0)

        # slight preference for comfortable mid-height climb (40..92px)
        comfort = 12.0 - abs(best_climb - 68.0) * 0.1
        return (utility + max(0.0, comfort), best_support_y)

    def _build_verified_corridor_boxes(
        self,
        pts: list[Vec2] | None = None,
        gravity_dir: int = 1,
    ) -> list[tuple[float, float, float, float]]:
        path = self.verified_path_points if pts is None else pts
        pad_top = -115.0 if gravity_dir > 0 else -28.0
        pad_bot = 28.0 if gravity_dir > 0 else 115.0
        boxes: list[tuple[float, float, float, float]] = []
        for i in range(len(path) - 1):
            p0, p1 = path[i], path[i + 1]
            boxes.append(
                (
                    min(p0.x, p1.x) - 34.0,
                    min(p0.y, p1.y) + pad_top,
                    max(p0.x, p1.x) + 34.0,
                    max(p0.y, p1.y) + pad_bot,
                )
            )
        return boxes

    def _get_active_corridor_boxes(self) -> tuple[list[tuple[float, float, float, float]], ...] | None:
        if not self._path_verified or not self.verified_path_points:
            return None
        if self.gravity_on_laugh:
            if not self._verified_inverted_path_points:
                return None
            return (
                self._build_verified_corridor_boxes(self.verified_path_points, 1),
                self._build_verified_corridor_boxes(self._verified_inverted_path_points, -1),
            )
        return (self._build_verified_corridor_boxes(self.verified_path_points, 1),)

    @staticmethod
    def _rects_clear_of_corridor(
        rects: list[RectF],
        corridor_boxes: list[tuple[float, float, float, float]],
    ) -> bool:
        for r in rects:
            rx0, ry0, rx1, ry1 = r.x, r.y, r.right, r.bottom
            for bx0, by0, bx1, by1 in corridor_boxes:
                if rx0 < bx1 and rx1 > bx0 and ry0 < by1 and ry1 > by0:
                    return False
        return True

    def _is_platform_solvable_across_sweep(
        self,
        pl: TrapPlatform,
        center: Vec2,
        range_v: Vec2,
        other_rects: list[RectF],
    ) -> bool:
        offsets = [Vec2(0.0, 0.0)]
        if range_v.x > 0.0:
            offsets.append(Vec2(-range_v.x, 0.0))
            offsets.append(Vec2(range_v.x, 0.0))
        if range_v.y > 0.0:
            offsets.append(Vec2(0.0, -range_v.y))
            offsets.append(Vec2(0.0, range_v.y))

        corridors = self._get_active_corridor_boxes()

        spawn_pos = self.player.spawn_position
        w = float(max(2, pl.width_tiles)) * 40.0
        for off in offsets:
            p = center + off
            test_rect = RectF(p.x - w * 0.5, p.y - 11.0, w, 22.0)
            if corridors is not None and all(
                self._rects_clear_of_corridor([test_rect], cb) for cb in corridors
            ):
                continue
            if not LevelSolvabilityChecker.is_level_solvable(
                self._base_solid_cells,
                self._active_plan_holes,
                self._active_plan_walls,
                self._active_plan_spikes,
                spawn_pos,
                self._goal_positions,
                self.gravity_on_laugh,
                [*other_rects, test_rect],
            ):
                return False
        return True

    def _is_stair_solvable_across_configs(
        self,
        st: TrapStairs,
        other_rects: list[RectF],
    ) -> bool:
        corridors = self._get_active_corridor_boxes()

        spawn_pos = self.player.spawn_position
        for cfg in AdaptiveAIBrain.STAIR_CONFIGS:
            step_rects = st.get_step_rects_for_config(cfg)
            if corridors is not None and all(
                self._rects_clear_of_corridor(step_rects, cb) for cb in corridors
            ):
                continue
            if not LevelSolvabilityChecker.is_level_solvable(
                self._base_solid_cells,
                self._active_plan_holes,
                self._active_plan_walls,
                self._active_plan_spikes,
                spawn_pos,
                self._goal_positions,
                self.gravity_on_laugh,
                [*other_rects, *step_rects],
            ):
                return False
        return True

    def _place_adaptive_platforms_and_stairs(self) -> None:
        surfaces, reachable, placed_plats, placed_stairs = self._run_platform_stair_placement(
            use_variety=True
        )
        if not all(r for r, s in zip(reachable, surfaces) if s["is_base"]):
            surfaces, reachable, placed_plats, placed_stairs = self._run_platform_stair_placement(
                use_variety=False
            )
        self._recent_plats.extend(placed_plats)
        self._recent_stairs.extend(placed_stairs)

    @staticmethod
    def _is_rect_clear_fast(
        rx0: float,
        ry0: float,
        rx1: float,
        ry1: float,
        below_clear: float,
        solid_grid: list[bool],
        forbidden_boxes: list[tuple[float, float, float, float]],
        placed_boxes: list[tuple[float, float, float, float]],
    ) -> bool:
        if rx0 < 60.0 or rx1 > 1220.0 or ry0 < 110.0 or ry1 > 600.0:
            return False

        # Combined body+side, headroom, and underneath solid checks on flat grid
        inv_tile = 1.0 / TILE_SIZE
        cols = COLS
        cols_m1 = COLS - 1
        rows_m1 = ROWS - 1
        checks = (
            (rx0 - 20.0, ry0 - 10.0, rx1 + 20.0, ry1 + 10.0),
            (rx0 - 4.0, ry0 - 56.0, rx1 + 4.0, ry0),
            (rx0 - 4.0, ry1, rx1 + 4.0, ry1 + below_clear),
        )
        for bx0, by0, bx1, by1 in checks:
            c0 = int(bx0 * inv_tile)
            c1 = int((bx1 - 0.1) * inv_tile)
            r0 = int(by0 * inv_tile)
            r1 = int((by1 - 0.1) * inv_tile)
            if c0 < 0:
                c0 = 0
            if c1 > cols_m1:
                c1 = cols_m1
            if r0 < 0:
                r0 = 0
            if r1 > rows_m1:
                r1 = rows_m1
            for r in range(r0, r1 + 1):
                row_off = r * cols
                for c in range(c0, c1 + 1):
                    if solid_grid[row_off + c]:
                        return False

        for fx0, fy0, fx1, fy1 in forbidden_boxes:
            if rx0 < fx1 and rx1 > fx0 and ry0 < fy1 and ry1 > fy0:
                return False
        for px0, py0, px1, py1 in placed_boxes:
            if rx0 < px1 and rx1 > px0 and ry0 < py1 and ry1 > py0:
                return False
        return True

    def _build_dynamic_clearance_cache(
        self,
    ) -> tuple[list[bool], list[tuple[float, float, float, float]], list[tuple[float, float]]]:
        solid_grid = [False] * (COLS * ROWS)
        for sc, sr in self._base_solid_cells:
            if 0 <= sc < COLS and 0 <= sr < ROWS:
                solid_grid[sr * COLS + sc] = True

        forbidden: list[tuple[float, float, float, float]] = []
        for w in self._active_plan_walls:
            for wr in (w["rect_idle"], w["rect_shifted"]):
                forbidden.append((wr.x - 22.0, wr.y - 50.0, wr.right + 22.0, wr.bottom + 50.0))
        for s in self._active_plan_spikes:
            sr = s["rect"]
            forbidden.append((sr.x - 18.0, sr.y - 48.0, sr.right + 18.0, sr.bottom + 48.0))
        sp = self.player.spawn_position
        forbidden.append((sp.x - 64.0, sp.y - 115.0, sp.x + 64.0, sp.y + 10.0))
        for gp in self._goal_positions:
            forbidden.append((gp.x - 48.0, gp.y - 84.0, gp.x + 48.0, gp.y + 12.0))
        for npc in self.helper_npcs:
            np_pos = npc.position
            forbidden.append((np_pos.x - 48.0, np_pos.y - 72.0, np_pos.x + 48.0, np_pos.y + 12.0))
        for gear in self.golden_gears:
            gp = gear.position
            forbidden.append((gp.x - 24.0, gp.y - 24.0, gp.x + 24.0, gp.y + 24.0))
            forbidden.append((gp.x - 22.0, gp.y - 66.0, gp.x + 22.0, gp.y))

        # Deduplicate stair (anchor + offset) pairs across all 5 MCTS configs
        seen_offsets: set[tuple[int, int]] = set()
        unique_stair_offsets: list[tuple[float, float]] = []
        for cfg in AdaptiveAIBrain.STAIR_CONFIGS:
            steps = cfg.get("steps", [])
            for i in range(min(3, len(steps))):
                step = steps[i]
                if not bool(step["active"]):
                    continue
                off = TrapStairs.BASE_ANCHORS[i] + step["offset"]
                key = (int(round(off.x)), int(round(off.y)))
                if key not in seen_offsets:
                    seen_offsets.add(key)
                    unique_stair_offsets.append((off.x, off.y))

        return solid_grid, forbidden, unique_stair_offsets

    def _run_platform_stair_placement(
        self, use_variety: bool
    ) -> tuple[list[dict[str, Any]], list[bool], list[list[int]], list[list[int]]]:
        spawn_pos = self.player.spawn_position
        surfaces = self._get_base_surfaces()
        reachable = self._compute_reachable_surfaces(surfaces, spawn_pos)
        gear_reached = self._compute_gear_reachability(surfaces, reachable)
        placed_rects: list[RectF] = []
        placed_boxes: list[tuple[float, float, float, float]] = []
        placed_plats: list[list[int]] = []
        placed_stairs: list[list[int]] = []
        self._stair_support_y.clear()
        solid_grid, forbidden_boxes, unique_stair_offsets = self._build_dynamic_clearance_cache()

        intensity = self._get_level_intensity()
        lvl_speed_mult = float(intensity["speed_mult"])
        lvl_range_mult = float(intensity["range_mult"])
        lvl_tel_mult = float(intensity["telegraph_mult"])
        lvl_stair_cd = float(intensity["stair_cooldown"])

        # 1. Place floating moving platforms so they are reachable, clear, and useful
        for i, pl in enumerate(self.platforms):
            pl.visible = False
            pl.configure_and_reset(Vec2(-400.0, -400.0), 2, Vec2(0.0, 0.0), "unused")

            range_options = (
                [Vec2(56.0, 0.0), Vec2(40.0, 0.0), Vec2(24.0, 0.0)]
                if (i % 2 == 0)
                else [Vec2(46.0, 14.0), Vec2(36.0, 0.0), Vec2(20.0, 0.0)]
            )

            scored_cands: list[tuple[float, Vec2, Vec2]] = []
            # align platform top surfaces with 40px tile rows so A* solvability checker recognizes them
            for r_row in range(5, 14):
                y_val = float(r_row) * TILE_SIZE + 11.0
                for x_val in range(140, 1141, 20):
                    cand = Vec2(float(x_val), y_val)
                    chosen_range: Vec2 | None = None
                    for rv in range_options:
                        if self._is_rect_clear_fast(
                            cand.x - 40.0 - rv.x,
                            cand.y - 11.0 - rv.y,
                            cand.x + 40.0 + rv.x,
                            cand.y + 11.0 + rv.y,
                            56.0,
                            solid_grid,
                            forbidden_boxes,
                            placed_boxes,
                        ):
                            chosen_range = rv
                            break
                    if chosen_range is None:
                        continue

                    cand_surf = {
                        "lx": cand.x - 40.0,
                        "rx": cand.x + 40.0,
                        "y": cand.y - 11.0,
                        "is_base": False,
                    }
                    highest_top = cand.y - 11.0 - chosen_range.y
                    score, _ = self._score_candidate_surfaces(
                        [cand_surf], surfaces, reachable, gear_reached, highest_top
                    )
                    if score > 0.0:
                        jitter = 0.0
                        rec_pen = 0.0
                        if use_variety:
                            p_col = int(cand.x // TILE_SIZE)
                            p_row = int(cand.y // TILE_SIZE)
                            for age, pair in enumerate(reversed(self._recent_plats)):
                                if abs(p_col - pair[0]) <= 2 and abs(p_row - pair[1]) <= 2:
                                    rec_pen -= 22.0 / (1.0 + 0.6 * age)
                            jitter = self.rng.uniform(0.0, 16.0)
                        scored_cands.append((score + rec_pen + jitter, cand, chosen_range))

            scored_cands.sort(key=lambda item: item[0], reverse=True)
            other_rects = self._collect_platform_and_stair_rects()
            for _, cand, rv in scored_cands[:24]:
                pl.visible = True
                safe_min = Vec2(cand.x - rv.x, cand.y - rv.y)
                safe_max = Vec2(cand.x + rv.x, cand.y + rv.y)
                pl.configure_and_reset(
                    cand,
                    2,
                    rv,
                    f"platform_{i}",
                    safe_min,
                    safe_max,
                    speed_mult=lvl_speed_mult,
                )
                if self._is_platform_solvable_across_sweep(pl, cand, rv, other_rects):
                    swept = RectF(
                        cand.x - 40.0 - rv.x,
                        cand.y - 11.0 - rv.y,
                        80.0 + rv.x * 2.0,
                        22.0 + rv.y * 2.0,
                    )
                    placed_rects.append(swept)
                    placed_boxes.append(
                        (swept.x - 20.0, swept.y - 54.0, swept.right + 20.0, swept.bottom + 54.0)
                    )
                    placed_plats.append([int(cand.x // TILE_SIZE), int(cand.y // TILE_SIZE)])
                    surfaces.append(
                        {"lx": cand.x - 40.0, "rx": cand.x + 40.0, "y": cand.y - 11.0, "is_base": False}
                    )
                    reachable = self._compute_reachable_surfaces(surfaces, spawn_pos)
                    gear_reached = self._compute_gear_reachability(surfaces, reachable)
                    break
                pl.visible = False
                pl.configure_and_reset(Vec2(-400.0, -400.0), 2, Vec2(0.0, 0.0), "unused")

        # 2. Place stairs so all 5 MCTS configs stay clear, reachable, and useful
        hw_st = TrapStairs.STEP_SIZE.x * 0.5
        hh_st = TrapStairs.STEP_SIZE.y * 0.5
        for st in self.stairs:
            st.visible = False
            st.configure_and_reset(Vec2(-400.0, -400.0), "unused")

            scored_stairs: list[tuple[float, Vec2, float]] = []
            for y_val in range(205, 536, 15):
                for x_val in range(160, 1121, 20):
                    cand = Vec2(float(x_val), float(y_val))
                    clear = True
                    for ox, oy in unique_stair_offsets:
                        scx = cand.x + ox
                        scy = cand.y + oy
                        if not self._is_rect_clear_fast(
                            scx - hw_st,
                            scy - hh_st,
                            scx + hw_st,
                            scy + hh_st,
                            50.0,
                            solid_grid,
                            forbidden_boxes,
                            placed_boxes,
                        ):
                            clear = False
                            break
                    if not clear:
                        continue

                    cand_surfs = self._get_stair_surfaces_at(cand)
                    # keep step 1 in Drop-Lead reachable when step 0 hides
                    highest_entry = cand.y + 15.0
                    score, support_y = self._score_candidate_surfaces(
                        cand_surfs,
                        surfaces,
                        reachable,
                        gear_reached,
                        highest_entry,
                        require_first_reachable=True,
                    )
                    if score > 0.0:
                        if support_y - (cand.y - 17.0) <= 104.0:
                            score += 12.0
                        jitter = 0.0
                        rec_pen = 0.0
                        if use_variety:
                            st_col = int(cand.x // TILE_SIZE)
                            st_row = int(cand.y // TILE_SIZE)
                            for age, pair in enumerate(reversed(self._recent_stairs)):
                                if abs(st_col - pair[0]) <= 2 and abs(st_row - pair[1]) <= 2:
                                    rec_pen -= 22.0 / (1.0 + 0.6 * age)
                            jitter = self.rng.uniform(0.0, 16.0)
                        scored_stairs.append((score + rec_pen + jitter, cand, support_y))

            scored_stairs.sort(key=lambda item: item[0], reverse=True)
            other_rects = self._collect_platform_and_stair_rects()
            for _, cand, support_y in scored_stairs[:12]:
                st.visible = True
                st.configure_and_reset(
                    cand,
                    "stairs_0",
                    trigger_range=195.0 * lvl_range_mult,
                    telegraph_time=clamp(0.28 * lvl_tel_mult, 0.16, 0.30),
                    shift_cooldown=lvl_stair_cd,
                )
                if self._is_stair_solvable_across_configs(st, other_rects):
                    self._stair_support_y[id(st)] = support_y
                    srect = RectF(cand.x - 72.0, cand.y - 49.0, 148.0, 82.0)
                    placed_rects.append(srect)
                    placed_boxes.append(
                        (srect.x - 20.0, srect.y - 54.0, srect.right + 20.0, srect.bottom + 54.0)
                    )
                    placed_stairs.append([int(cand.x // TILE_SIZE), int(cand.y // TILE_SIZE)])
                    surfaces.extend(self._get_stair_surfaces_at(cand))
                    reachable = self._compute_reachable_surfaces(surfaces, spawn_pos)
                    gear_reached = self._compute_gear_reachability(surfaces, reachable)
                    break
                st.visible = False
                st.configure_and_reset(Vec2(-400.0, -400.0), "unused")

        return surfaces, reachable, placed_plats, placed_stairs

    def _get_stair_surfaces_at(self, center: Vec2) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        hw = TrapStairs.STEP_SIZE.x * 0.5
        hh = TrapStairs.STEP_SIZE.y * 0.5
        for anchor in TrapStairs.BASE_ANCHORS:
            sc = center + anchor
            out.append({"lx": sc.x - hw, "rx": sc.x + hw, "y": sc.y - hh, "is_base": False})
        return out

    def _is_stair_spot_clear_all_configs(self, center: Vec2, placed_rects: list[RectF]) -> bool:
        hw = TrapStairs.STEP_SIZE.x * 0.5
        hh = TrapStairs.STEP_SIZE.y * 0.5
        for cfg in AdaptiveAIBrain.STAIR_CONFIGS:
            steps = cfg.get("steps", [])
            for i in range(min(3, len(steps))):
                step = steps[i]
                if not bool(step["active"]):
                    continue
                sc = center + TrapStairs.BASE_ANCHORS[i] + step["offset"]
                rect = RectF(sc.x - hw, sc.y - hh, TrapStairs.STEP_SIZE.x, TrapStairs.STEP_SIZE.y)
                if not self._is_rect_clear_for_dynamic(rect, 50.0, placed_rects):
                    return False
        return True

    def _is_stair_config_safe_runtime(self, st: TrapStairs, cfg: dict[str, Any]) -> bool:
        other_rects: list[RectF] = []
        for pl in self.platforms:
            if pl.visible:
                w = float(max(2, pl.width_tiles)) * 40.0
                other_rects.append(
                    RectF(
                        pl.safe_min.x - w * 0.5,
                        pl.safe_min.y - 11.0,
                        (pl.safe_max.x - pl.safe_min.x) + w,
                        (pl.safe_max.y - pl.safe_min.y) + 22.0,
                    )
                )
        for other_st in self.stairs:
            if other_st.visible and other_st is not st:
                other_rects.extend(other_st.get_current_step_rects())

        step_rects = st.get_step_rects_for_config(cfg)
        if not step_rects:
            return False
        for rect in step_rects:
            if not self._is_rect_clear_for_dynamic(rect, 50.0, other_rects):
                return False

        # keep at least one active step within jump reach of the stair's support ledge
        support_y = self._stair_support_y.get(id(st), -1.0)
        if support_y > 0.0:
            if not any(support_y - sr.top <= 104.0 for sr in step_rects):
                return False
        return True

    def _collect_platform_and_stair_rects(
        self,
        override_stair: TrapStairs | None = None,
        override_cfg: dict[str, Any] | None = None,
    ) -> list[RectF]:
        out: list[RectF] = []
        for pl in self.platforms:
            if pl.visible:
                out.append(pl.get_current_rect())
        for st in self.stairs:
            if st.visible:
                if st is override_stair and override_cfg:
                    out.extend(st.get_step_rects_for_config(override_cfg))
                else:
                    out.extend(st.get_current_step_rects())
        return out

    def _relocate_agents_to_plan(
        self,
        hole_picks: list[dict[str, Any]],
        wall_picks: list[dict[str, Any]],
        spike_picks: list[dict[str, Any]],
        from_respawn: bool,
    ) -> None:
        placed_positions: list[Vec2] = []
        for ag in self.agents:
            target = Vec2(self.rng.uniform(240.0, 920.0), self.rng.uniform(205.0, 295.0))
            callout = "Relocating!"
            if ag.agent_type == AgentType.HOLE and hole_picks:
                p: Vec2 = hole_picks[0]["pos"]
                target = Vec2(p.x, clamp(p.y - 165.0, 198.0, 440.0))
                callout = f"Pit @ col {hole_picks[0]['col']}!"
            elif ag.agent_type == AgentType.WALL and wall_picks:
                p = wall_picks[0]["pos"]
                target = Vec2(p.x, clamp(p.y - 155.0, 198.0, 440.0))
                callout = f"Wall @ col {wall_picks[0]['col']}!"
            elif ag.agent_type == AgentType.SPIKE and spike_picks:
                p = spike_picks[0]["pos"]
                y_off = 125.0 if spike_picks[0]["dir"] == 1 else -150.0
                target = Vec2(p.x, clamp(p.y + y_off, 198.0, 440.0))
                callout = f"Spikes @ col {spike_picks[0]['col']}!"

            for _ in range(6):
                for other in placed_positions:
                    if abs(target.x - other.x) < 195.0 and abs(target.y - other.y) < 126.0:
                        if target.y + 126.0 <= 440.0:
                            target = Vec2(target.x, target.y + 126.0)
                        else:
                            shift = -210.0 if target.x > 640.0 else 210.0
                            target = Vec2(clamp(target.x + shift, 125.0, 1140.0), target.y)
            placed_positions.append(target)

            if from_respawn:
                ag.relocate_to(target, "", 1.50)
            else:
                ag.relocate_to(target, callout, 1.55)

    # ------------------------------------------------------------------
    # CANDIDATE SCANNING & SCORING HELPERS
    # ------------------------------------------------------------------
    def _scan_arena_candidates(self, spawn_pos: Vec2) -> dict[str, list[dict[str, Any]]]:
        walkable: list[tuple[int, int]] = []
        hole_cands: list[dict[str, Any]] = []
        wall_cands: list[dict[str, Any]] = []
        spike_cands: list[dict[str, Any]] = []

        for r in range(2, ROWS - 1):
            for c in range(2, COLS - 2):
                if (
                    (c, r) in self._base_solid_cells
                    and (c, r - 1) not in self._base_solid_cells
                    and (c, r - 2) not in self._base_solid_cells
                ):
                    walkable.append((c, r))

        # 1A. Carvable 1- or 2-tile floor segments
        for cx, cy in walkable:
            for w in (1, 2):
                center_x = float(cx) * TILE_SIZE + float(w) * 20.0
                top_y = float(cy) * TILE_SIZE
                if self._is_in_safe_zone(Vec2(center_x, top_y), spawn_pos, 150.0, 130.0):
                    continue
                if (cx - 1, cy) not in self._base_solid_cells or (cx + w, cy) not in self._base_solid_cells:
                    continue
                valid = True
                for dc in range(w):
                    cc = cx + dc
                    if (
                        (cc, cy) not in self._base_solid_cells
                        or (cc, cy - 1) in self._base_solid_cells
                        or (cc, cy - 2) in self._base_solid_cells
                    ):
                        valid = False
                        break
                    if self._is_near_helper_or_button(Vec2(float(cc) * TILE_SIZE + 20.0, top_y)):
                        valid = False
                        break
                if valid:
                    hole_cands.append(
                        {
                            "col": cx,
                            "row": cy,
                            "width": w,
                            "carve": True,
                            "button": False,
                            "pos": Vec2(center_x, top_y + 20.0),
                            "group_id": "combo_a",
                            "role": "primary",
                        }
                    )

        # 1B. Existing 2..3 tile gaps
        for r in range(4, ROWS - 1):
            c = 2
            while c < COLS - 3:
                if (c - 1, r) in self._base_solid_cells and (c, r) not in self._base_solid_cells:
                    w = 0
                    while c + w < COLS - 2 and (c + w, r) not in self._base_solid_cells and w < 4:
                        w += 1
                    if 2 <= w <= 3 and (c + w, r) in self._base_solid_cells:
                        gx = float(c) * TILE_SIZE + float(w) * 20.0
                        ty = float(r) * TILE_SIZE
                        if not self._is_in_safe_zone(
                            Vec2(gx, ty), spawn_pos, 135.0, 110.0
                        ) and not self._is_near_helper_or_button(Vec2(gx, ty)):
                            hole_cands.append(
                                {
                                    "col": c,
                                    "row": r,
                                    "width": w,
                                    "carve": False,
                                    "button": False,
                                    "pos": Vec2(gx, ty + 20.0),
                                    "group_id": "combo_a",
                                    "role": "primary",
                                }
                            )
                    c += max(1, w)
                else:
                    c += 1

        # 2. Wall candidates
        for cx, cy in walkable:
            wx = float(cx) * TILE_SIZE + 20.0
            floor_y = float(cy) * TILE_SIZE
            if self._is_in_safe_zone(Vec2(wx, floor_y), spawn_pos, 165.0, 125.0):
                continue
            if self._is_near_helper_or_button(Vec2(wx, floor_y)):
                continue

            if (cx, cy + 1) in self._base_solid_cells:
                home = Vec2(wx, float(cy + 1) * TILE_SIZE)
                wall_cands.append(
                    self._make_wall_plan_dict(
                        home, Vec2(0.0, -80.0), 1, 2, "combo_a", "primary", 155.0, 0.27, 0.0, False, cx
                    )
                )
            else:
                home_1x1 = Vec2(wx, float(cy) * TILE_SIZE + 20.0)
                wall_cands.append(
                    self._make_wall_plan_dict(
                        home_1x1, Vec2(0.0, -40.0), 1, 1, "combo_a", "primary", 145.0, 0.27, 0.0, False, cx
                    )
                )

            if (cx - 1, cy - 1) not in self._base_solid_cells and (
                cx - 1,
                cy - 2,
            ) not in self._base_solid_cells:
                h_home = Vec2(wx, floor_y - 40.0)
                wall_cands.append(
                    self._make_wall_plan_dict(
                        h_home, Vec2(-40.0, 0.0), 1, 2, "combo_a", "primary", 155.0, 0.26, 0.0, False, cx
                    )
                )

        # Ceiling drop-down walls
        for r in range(1, 12):
            for c in range(5, COLS - 5):
                if (c, r) in self._base_solid_cells and (c, r - 1) in self._base_solid_cells:
                    if (c, r + 1) not in self._base_solid_cells and (c, r + 2) not in self._base_solid_cells:
                        wx = float(c) * TILE_SIZE + 20.0
                        home_c = Vec2(wx, float(r) * TILE_SIZE)
                        if not self._is_in_safe_zone(
                            home_c, spawn_pos, 155.0, 120.0
                        ) and not self._is_near_helper_or_button(home_c):
                            wall_cands.append(
                                self._make_wall_plan_dict(
                                    home_c,
                                    Vec2(0.0, 80.0),
                                    1,
                                    2,
                                    "combo_a",
                                    "primary",
                                    160.0,
                                    0.28,
                                    0.0,
                                    False,
                                    c,
                                )
                            )

        # 3. Spike candidates (Floor Up + Ceiling Down)
        for cx, cy in walkable:
            for span in (1, 2):
                if span == 2 and (cx + 1, cy) not in self._base_solid_cells:
                    continue
                if span == 2 and (
                    (cx + 1, cy - 1) in self._base_solid_cells or (cx + 1, cy - 2) in self._base_solid_cells
                ):
                    continue
                sx = float(cx) * TILE_SIZE + float(span) * 20.0
                sy = float(cy) * TILE_SIZE
                if self._is_in_safe_zone(
                    Vec2(sx, sy), spawn_pos, 150.0, 115.0
                ) or self._is_near_helper_or_button(Vec2(sx, sy)):
                    continue
                spike_cands.append(
                    self._make_spike_plan_dict(
                        Vec2(sx, sy), 0, span, "combo_a", "primary", 130.0, 0.28, False, False, cx
                    )
                )

        for r in range(1, 13):
            for c in range(4, COLS - 4):
                if (c, r) in self._base_solid_cells and (c, r + 1) not in self._base_solid_cells:
                    sx = float(c) * TILE_SIZE + 20.0
                    sy = float(r + 1) * TILE_SIZE
                    if self._is_in_safe_zone(
                        Vec2(sx, sy), spawn_pos, 140.0, 115.0
                    ) or self._is_near_helper_or_button(Vec2(sx, sy)):
                        continue
                    spike_cands.append(
                        self._make_spike_plan_dict(
                            Vec2(sx, sy), 1, 1, "combo_a", "primary", 135.0, 0.28, False, False, c
                        )
                    )

        return {"holes": hole_cands, "walls": wall_cands, "spikes": spike_cands}

    @staticmethod
    def _make_wall_plan_dict(
        home: Vec2,
        move_off: Vec2,
        w_tiles: int,
        h_tiles: int,
        gid: str,
        w_role: str,
        trig_range: float,
        tel: float,
        auto_ret: float,
        is_button: bool,
        col: int = -1,
    ) -> dict[str, Any]:
        size = Vec2(float(w_tiles) * TILE_SIZE, float(h_tiles) * TILE_SIZE)
        half = size * 0.5
        c_guess = col if col >= 0 else int(math.floor(home.x / TILE_SIZE))
        return {
            "pos": home,
            "col": c_guess,
            "move_offset": move_off,
            "w_tiles": w_tiles,
            "h_tiles": h_tiles,
            "group_id": gid,
            "role": w_role,
            "trigger_range": trig_range,
            "telegraph": tel,
            "auto_return": auto_ret,
            "button": is_button,
            "rect_idle": RectF(home.x - half.x, home.y - half.y, size.x, size.y),
            "rect_shifted": RectF(home.x + move_off.x - half.x, home.y + move_off.y - half.y, size.x, size.y),
        }

    @staticmethod
    def _make_spike_plan_dict(
        pos: Vec2,
        direction: int,
        span: int,
        gid: str,
        s_role: str,
        trig_range: float,
        tel: float,
        always_ext: bool,
        is_button: bool,
        col: int = -1,
    ) -> dict[str, Any]:
        w = float(max(1, span)) * TILE_SIZE - 10.0
        if direction == 0:
            rect = RectF(pos.x - w * 0.5, pos.y - 14.0, w, 14.0)
        elif direction == 1:
            rect = RectF(pos.x - w * 0.5, pos.y, w, 14.0)
        else:
            rect = RectF(pos.x - 7.0, pos.y - w * 0.5, 14.0, w)
        c_guess = col if col >= 0 else int(math.floor(pos.x / TILE_SIZE))
        return {
            "pos": pos,
            "col": c_guess,
            "dir": direction,
            "span": span,
            "group_id": gid,
            "role": s_role,
            "trigger_range": trig_range,
            "telegraph": tel,
            "always_ext": always_ext,
            "button": is_button,
            "rect": rect,
        }

    def _is_in_safe_zone(self, pos: Vec2, spawn_pos: Vec2, spawn_rad: float, goal_rad: float) -> bool:
        if pos.distance_to(spawn_pos) < spawn_rad:
            return True
        return any(pos.distance_to(gp) < goal_rad for gp in self._goal_positions)

    def _is_near_helper_or_button(self, pos: Vec2) -> bool:
        if any(pos.distance_to(npc.position) < 90.0 for npc in self.helper_npcs):
            return True
        if any(pos.distance_to(bf.position) < 85.0 for bf in self._button_floors):
            return True
        if any(pos.distance_to(bw.home_position) < 85.0 for bw in self._button_walls):
            return True
        if any(bs.always_extended and pos.distance_to(bs.position) < 75.0 for bs in self._button_spikes):
            return True
        return False

    @staticmethod
    def _recency_penalty(
        col: int, row: int, history: list[list[int]], col_radius: int = 2
    ) -> float:
        pen = 0.0
        for age, pair in enumerate(reversed(history)):
            hc, hr = int(pair[0]), int(pair[1])
            decay = 1.0 + 0.55 * float(age)
            if abs(col - hc) <= 1 and abs(row - hr) <= 1:
                pen -= 11.0 / decay
            elif abs(col - hc) <= col_radius:
                pen -= 6.5 / decay
        return max(-18.0, pen)

    @staticmethod
    def _zone_bonus(pos: Vec2, spawn_pos: Vec2, zone_mode: str) -> float:
        d = pos.distance_to(spawn_pos)
        if zone_mode == "early":
            return 1.6 if 160.0 <= d <= 560.0 else 0.0
        if zone_mode == "mid":
            return 1.8 if 340.0 <= d <= 860.0 else 0.0
        if zone_mode == "spread":
            return 1.5 if 220.0 <= d <= 980.0 else 0.0
        if zone_mode == "upper":
            return 2.4 if pos.y < spawn_pos.y - 60.0 else 0.0
        return 0.0

    def _sort_hole_candidates(
        self,
        cands: list[dict[str, Any]],
        existing: list[dict[str, Any]],
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> None:
        for c in cands:
            c["_score"] = self._score_hole_candidate(c, existing, spawn_pos, zone_mode)
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _sort_wall_candidates(
        self,
        cands: list[dict[str, Any]],
        hole_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> None:
        for c in cands:
            c["_score"] = self._score_wall_candidate(c, hole_focus, existing, strat, spawn_pos, zone_mode)
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _sort_spike_candidates(
        self,
        cands: list[dict[str, Any]],
        hole_focus: Vec2,
        wall_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        s_idx: int,
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> None:
        for c in cands:
            c["_score"] = self._score_spike_candidate(
                c, hole_focus, wall_focus, existing, strat, s_idx, spawn_pos, zone_mode
            )
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _score_hole_candidate(
        self,
        h: dict[str, Any],
        existing: list[dict[str, Any]],
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> float:
        s = self.rng.uniform(0.0, 6.0)
        if h["carve"]:
            s += 0.9
        h_col = int(h["col"])
        h_row = int(h["row"])
        h_pos: Vec2 = h["pos"]
        s += self._zone_bonus(h_pos, spawn_pos, zone_mode)
        if self._recent_holes:
            s += self._recency_penalty(h_col, h_row, self._recent_holes, col_radius=2)
        else:
            for pc in self._prev_hole_cols:
                if abs(h_col - pc) <= 2:
                    s -= 6.0
        if existing:
            ex_pos: Vec2 = existing[0]["pos"]
            if abs(h_pos.x - ex_pos.x) > 260.0:
                s += 2.5
        return s

    def _score_wall_candidate(
        self,
        w: dict[str, Any],
        hole_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> float:
        s = self.rng.uniform(0.0, 5.5)
        w_col = int(w["col"])
        w_pos: Vec2 = w["pos"]
        w_row = int(math.floor(w_pos.y / TILE_SIZE))
        w_move: Vec2 = w["move_offset"]
        s += self._zone_bonus(w_pos, spawn_pos, zone_mode)
        if self._recent_walls:
            s += self._recency_penalty(w_col, w_row, self._recent_walls, col_radius=2)
        else:
            for pc in self._prev_wall_cols:
                if abs(w_col - pc) <= 2:
                    s -= 6.0
        if hole_focus != Vec2(0.0, 0.0) and not existing:
            dx = w_pos.x - hole_focus.x
            dy = abs(w_pos.y - hole_focus.y)
            if strat in (0, 1, 2) and 60.0 <= dx <= 185.0 and dy < 120.0:
                s += 2.4
            elif strat == 2 and abs(dx) <= 100.0 and w_move.y > 0.0:
                s += 2.2
        if self.gravity_on_laugh and w_move.y > 0.0:
            s += 1.8
        return s

    def _score_spike_candidate(
        self,
        sp: dict[str, Any],
        hole_focus: Vec2,
        wall_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        s_idx: int,
        spawn_pos: Vec2,
        zone_mode: str,
    ) -> float:
        s = self.rng.uniform(0.0, 5.8)
        sp_col = int(sp["col"])
        sp_pos: Vec2 = sp["pos"]
        sp_row = int(math.floor(sp_pos.y / TILE_SIZE))
        sp_dir = int(sp["dir"])
        s += self._zone_bonus(sp_pos, spawn_pos, zone_mode)
        if self._recent_spikes:
            s += self._recency_penalty(sp_col, sp_row, self._recent_spikes, col_radius=1)
        else:
            for pc in self._prev_spike_cols:
                if abs(sp_col - pc) <= 1:
                    s -= 5.5
        if s_idx == 0:
            if wall_focus != Vec2(0.0, 0.0):
                dx = sp_pos.x - wall_focus.x
                dy = abs(sp_pos.y - wall_focus.y)
                if strat == 0 and 65.0 <= dx <= 155.0 and dy < 110.0:
                    s += 2.5
                elif abs(dx) <= 130.0 and sp_dir == 1:
                    s += 1.8
            if hole_focus != Vec2(0.0, 0.0):
                hdx = sp_pos.x - hole_focus.x
                if 55.0 <= abs(hdx) <= 130.0:
                    s += 1.6
        if self.gravity_on_laugh and sp_dir == 1 and s_idx == 1:
            s += 3.0
        if existing:
            min_d = min(sp_pos.distance_to(ex["pos"]) for ex in existing)
            if min_d > 260.0:
                s += 2.8
            elif min_d > 220.0:
                s += 1.4
        return s

    @staticmethod
    def _wall_swept_rect(w: dict[str, Any]) -> RectF:
        r_i: RectF = w["rect_idle"]
        r_s: RectF = w["rect_shifted"]
        x0 = min(r_i.x, r_s.x)
        y0 = min(r_i.y, r_s.y)
        x1 = max(r_i.right, r_s.right)
        y1 = max(r_i.bottom, r_s.bottom)
        return RectF(x0, y0, x1 - x0, y1 - y0)

    @staticmethod
    def _hole_band_rect(h: dict[str, Any], pad_y: float = 16.0) -> RectF:
        return RectF(
            float(h["col"]) * TILE_SIZE - 4.0,
            float(h["row"]) * TILE_SIZE - pad_y,
            float(h["width"]) * TILE_SIZE + 8.0,
            pad_y * 2.0 + 4.0,
        )

    @staticmethod
    def _overlaps_any_hole(h: dict[str, Any], holes_list: list[dict[str, Any]]) -> bool:
        for other in holes_list:
            if abs(int(h["row"]) - int(other["row"])) <= 1:
                a0 = int(h["col"])
                a1 = a0 + int(h["width"]) - 1
                b0 = int(other["col"])
                b1 = b0 + int(other["width"]) - 1
                if a0 <= b1 + 1 and a1 >= b0 - 1:
                    return True
        return False

    @classmethod
    def _hole_overlaps_invalid(
        cls,
        h: dict[str, Any],
        holes_list: list[dict[str, Any]],
        walls_list: list[dict[str, Any]],
        spikes_list: list[dict[str, Any]],
    ) -> bool:
        if cls._overlaps_any_hole(h, holes_list):
            return True
        h_wall_rect = cls._hole_band_rect(h, 84.0)
        for w in walls_list:
            if cls._wall_swept_rect(w).intersects(h_wall_rect):
                return True
        h_spike_rect = cls._hole_band_rect(h, 18.0)
        for s in spikes_list:
            if s["rect"].intersects(h_spike_rect):
                return True
        return False

    @classmethod
    def _wall_overlaps_holes_or_walls(
        cls,
        w: dict[str, Any],
        holes_list: list[dict[str, Any]],
        walls_list: list[dict[str, Any]],
        spikes_list: list[dict[str, Any]] | None = None,
    ) -> bool:
        w_swept = cls._wall_swept_rect(w)
        for other in walls_list:
            if w_swept.intersects(cls._wall_swept_rect(other)):
                return True
        for h in holes_list:
            h_rect = cls._hole_band_rect(h, 84.0)
            if w_swept.intersects(h_rect):
                return True
        if spikes_list:
            w_padded = w_swept.grow(6.0)
            for s in spikes_list:
                if w_padded.intersects(s["rect"]):
                    return True
        return False

    @classmethod
    def _spike_overlaps_invalid(
        cls,
        sp: dict[str, Any],
        holes_list: list[dict[str, Any]],
        walls_list: list[dict[str, Any]],
        spikes_list: list[dict[str, Any]],
    ) -> bool:
        sr: RectF = sp["rect"]
        if any(sr.grow(10.0).intersects(other["rect"]) for other in spikes_list):
            return True
        if any(sr.grow(6.0).intersects(cls._wall_swept_rect(w)) for w in walls_list):
            return True
        for h in holes_list:
            h_rect = cls._hole_band_rect(h, 16.0)
            if sr.intersects(h_rect):
                return True
        return False

    def _decode_prev_cols(self, sig: str) -> None:
        parts = sig.split("|")
        if len(parts) < 4:
            return
        self._prev_hole_cols = [int(t) for t in parts[1].split(",") if t]
        self._prev_wall_cols = [int(t) for t in parts[2].split(",") if t]
        self._prev_spike_cols = [int(t) for t in parts[3].split(",") if t]

    # ------------------------------------------------------------------
    # RUNTIME SIMULATION STEP
    # ------------------------------------------------------------------
    def _collect_solid_rects(self) -> list[tuple[RectF, Any]]:
        cells = tuple(self._live_solid_cells)
        if cells != getattr(self, "_cached_cells", None):
            self._cached_cells = cells
            self._static_solids = [
                (RectF(float(c) * TILE_SIZE, float(r) * TILE_SIZE, TILE_SIZE, TILE_SIZE), None)
                for c, r in cells
            ]
        solids: list[tuple[RectF, Any]] = self._static_solids.copy()
        for fl in self.floors:
            if fl.is_solid:
                solids.append((fl.solid_rect, fl))
        for wl in self.walls:
            if wl.visible:
                solids.append((wl.solid_rect, wl))
        for pl in self.platforms:
            if pl.visible:
                solids.append((pl.get_current_rect(), pl))
        for st in self.stairs:
            if st.visible:
                for sr in st.get_current_step_rects():
                    solids.append((sr, st))
        return solids

    def add_shake_trauma(self, amount: float) -> None:
        if not self.game_state.screen_shake_enabled:
            return
        self._shake_trauma = clamp(self._shake_trauma + float(amount), 0.0, 1.0)

    def trigger_feedback(self, tier: str) -> None:
        if tier == "small":
            self.add_shake_trauma(0.18)
        elif tier == "medium":
            self.add_shake_trauma(0.48)
            if not self.assets.headless:
                self.hitstop_timer = max(self.hitstop_timer, 0.04)
        elif tier == "large":
            self.add_shake_trauma(0.88)
            if not self.assets.headless:
                self.hitstop_timer = max(self.hitstop_timer, 0.065)

    def tick_realtime_fx(self, dt: float) -> None:
        """Advance shake and flash decay in real time (runs even during hitstop)."""
        self._shake_time += dt
        if self._grav_flash_alpha > 0.0:
            self._grav_flash_alpha = max(0.0, self._grav_flash_alpha - dt * 1.9)

        if self._shake_trauma > 0.0 and self.game_state.screen_shake_enabled:
            self._shake_trauma = max(0.0, self._shake_trauma - dt * 1.8)
        if self._shake_trauma > 0.001 and self.game_state.screen_shake_enabled:
            mag = (self._shake_trauma * self._shake_trauma) * 14.0
            t = self._shake_time
            ox = (math.sin(t * 47.3) * 0.65 + math.sin(t * 89.7 + 1.3) * 0.35) * mag
            oy = (math.sin(t * 53.1 + 2.1) * 0.65 + math.sin(t * 97.3 + 0.7) * 0.35) * mag
            self._shake_strength = mag
            self.camera_offset = Vec2(ox, oy)
        else:
            self._shake_trauma = 0.0
            self._shake_strength = 0.0
            self.camera_offset = Vec2(0.0, 0.0)

    def step(
        self,
        delta: float,
        move_input: float = 0.0,
        jump_just_pressed: bool = False,
        jump_just_released: bool = False,
        dash_just_pressed: bool = False,
    ) -> None:
        self._sim_time += delta
        self._fx_time += delta
        self._astar_checks_this_frame = 0

        # Advance pending timers
        if self._pending_timers:
            still: list[list[Any]] = []
            ready: list[Callable[[], None]] = []
            for item in self._pending_timers:
                item[0] -= delta
                if item[0] <= 0.0:
                    ready.append(item[1])
                else:
                    still.append(item)
            self._pending_timers = still
            for fn in ready:
                fn()

        self.tick_realtime_fx(delta)

        self._laugh_cooldown = max(0.0, self._laugh_cooldown - delta)
        self._gravity_cooldown = max(0.0, self._gravity_cooldown - delta)
        self._bot_repath_cd = max(0.0, self._bot_repath_cd - delta)

        if self.vault_fx:
            self.vault_fx.update(delta, self.walls, self.floors)

        # Update dynamic visuals/timers on all traps & actors
        for sp in self.spikes:
            sp.update(delta)
        for wl in self.walls:
            wl.update(delta)
        for st in self.stairs:
            st.update(delta)
        for ag in self.agents:
            ag.update(delta)
        for npc in self.helper_npcs:
            npc.update(delta)
        for gear in self.golden_gears:
            gear.update(delta)
        for portal in self.exit_portals:
            portal.update(delta)

        # Update Moving Platforms (Fuzzy + Kalman) before player physics so carry delta matches
        if not self.player.is_dead and not self.player.is_locked and self._rewind_lock <= 0.0:
            captured_fuzzy: dict[str, Any] | None = None
            for pl in self.platforms:
                if pl.visible:
                    decision = AdaptiveAIBrain.evaluate_platform_fuzzy(
                        pl.position, pl.home_position, pl.patrol_range, self.predictor, self.player.position
                    )
                    pl.apply_fuzzy_decision(decision, delta)
                    if captured_fuzzy is None or (
                        str(captured_fuzzy.get("mode", "PATROL")) == "PATROL"
                        and str(decision.get("mode", "PATROL")) != "PATROL"
                    ):
                        captured_fuzzy = dict(decision)
            if captured_fuzzy is not None:
                self._last_fuzzy_decision = captured_fuzzy
        else:
            for pl in self.platforms:
                if pl.visible and self._rewind_lock > 0.0:
                    pl.apply_fuzzy_decision({"mode": "PATROL"}, delta)

        solids = self._collect_solid_rects()
        # Bot controls
        if self.game_state.bot_player_enabled and not self.player.is_dead and not self.player.is_locked:
            self.player.bot_controlled = True
            if self.rl_policy is None and self.bot_player.needs_repath:
                self._repath_bot_from_current(force=False)
            target = next(
                (p for p in self.exit_portals if p.is_inverted == (self.player.gravity_dir < 0)),
                self.exit_portals[0] if self.exit_portals else None,
            )
            cmd = self.bot_player.compute_controls(
                self.player,
                delta,
                self._live_solid_cells,
                self.spikes,
                self.floors,
                self.walls,
                self._goal_positions,
                self.platforms,
                self.stairs,
                solids=solids,
                portal=target.hitbox if target else None,
            )
            self.player.set_bot_input(
                float(cmd["move"]),
                bool(cmd["jump_pressed"]),
                bool(cmd["jump_released"]),
                bool(cmd["dash_pressed"]),
            )
        elif self.player.bot_controlled:
            self.player.bot_controlled = False
            self.player.set_bot_input(0.0, False, False, False)

        self.player.physics_step(
            delta,
            move_input,
            jump_just_pressed,
            jump_just_released,
            dash_just_pressed,
            solids,
        )

        if self.vault_fx:
            self.vault_fx.track(self.player)
        p_aabb = self.player.aabb
        for fl in self.floors:
            fl.update(delta, None if self.player.is_dead or self.player.is_locked else p_aabb)

        if self.player.is_dead or self.player.is_locked:
            if self.particles is not None:
                ambient_col = (
                    self.theme.gravity_glow_rgb
                    if self.player.gravity_dir < 0
                    else self.theme.ambient_particle_color
                )
                self.particles.update(delta, ambient_color=ambient_col, gravity_dir=self.player.gravity_dir)
            return

        # Out-of-bounds pit/ceiling death
        if self.player.position.y > 760.0 or self.player.position.y < -65.0:
            self.player.die("pit")
            return

        # Spike collision check
        for sp in self.spikes:
            if sp.is_lethal and p_aabb.intersects(sp.hurt_rect):
                self._death_source = sp
                self.player.die("spike")
                return

        # Golden Gear pickup
        for gear in self.golden_gears:
            if gear.check_pickup(p_aabb, self.player.is_dead, self.player.is_locked):
                if self.particles is not None:
                    self.particles.emit_sparkle(gear.position, color=(252, 214, 78), count=14)
                if self.vault_fx:
                    self.vault_fx.collect(gear)
                self.trigger_feedback("medium")

        # Exit Portal check
        for portal in self.exit_portals:
            if portal.check_enter(p_aabb, self.player.is_dead):
                return

        if self.particles is not None:
            ambient_col = (
                self.theme.gravity_glow_rgb
                if self.player.gravity_dir < 0
                else self.theme.ambient_particle_color
            )
            self.particles.update(delta, ambient_color=ambient_col, gravity_dir=self.player.gravity_dir)

        # Kalman predictor update
        self.predictor.update_and_predict(
            self.player.position,
            self.player.velocity,
            self.player.on_floor,
            self.player.gravity_dir,
            delta,
            self._live_solid_cells,
        )

        if self._rewind_lock > 0.0:
            self._rewind_lock = max(0.0, self._rewind_lock - delta)
            return

        if self._relocate_timer > 0.0:
            self._relocate_timer = max(0.0, self._relocate_timer - delta)

        for ag in self.agents:
            ag.face_target(self.player.position.x)

        for npc in self.helper_npcs:
            npc.evaluate_player(self.player.position)

        self._evaluate_coordinated_traps()

    def _cand_overlaps_dynamic_world(self, rect: RectF) -> bool:
        for pl in self.platforms:
            if pl.visible and rect.intersects(pl.get_current_rect()):
                return True
        for st in self.stairs:
            if st.visible:
                for sr in st.get_current_step_rects():
                    if rect.intersects(sr):
                        return True
        for gear in self.golden_gears:
            gp = gear.position
            if rect.intersects(RectF(gp.x - 22.0, gp.y - 22.0, 44.0, 44.0)):
                return True
        for gp in self._goal_positions:
            if rect.intersects(RectF(gp.x - 42.0, gp.y - 72.0, 84.0, 84.0)):
                return True
        return False

    def _sync_active_plans(self) -> None:
        holes: list[dict[str, Any]] = []
        for bf in self._button_floors:
            hc = max(1, min(COLS - 2, int(round((bf.position.x - float(bf.width_tiles) * 20.0) / TILE_SIZE))))
            hr = max(1, min(ROWS - 1, int(round((bf.position.y - 20.0) / TILE_SIZE))))
            holes.append(
                {
                    "col": hc,
                    "row": hr,
                    "width": bf.width_tiles,
                    "carve": False,
                    "button": True,
                    "pos": bf.position,
                    "group_id": bf.group_id,
                    "role": "button",
                }
            )
        for fl in self._get_all_dyn_floors():
            if fl.visible and id(fl) in self._dyn_floor_plans:
                holes.append(self._dyn_floor_plans[id(fl)])
        self._active_plan_holes = holes

        walls: list[dict[str, Any]] = [
            self._make_wall_plan_dict(
                bw.home_position,
                bw.move_offset,
                bw.width_tiles,
                bw.height_tiles,
                bw.group_id,
                "button",
                bw.trigger_range,
                bw.telegraph_time,
                bw.auto_return_delay,
                True,
            )
            for bw in self._button_walls
        ]
        for wl in self._get_all_dyn_walls():
            if wl.visible and id(wl) in self._dyn_wall_plans:
                walls.append(self._dyn_wall_plans[id(wl)])
        self._active_plan_walls = walls

        spikes: list[dict[str, Any]] = [
            self._make_spike_plan_dict(
                bs.position,
                bs.direction,
                bs.span_tiles,
                bs.group_id,
                bs.role,
                bs.trigger_range,
                bs.telegraph_time,
                bs.always_extended,
                True,
            )
            for bs in self._button_spikes
        ]
        for sp in self._get_all_dyn_spikes():
            if sp.visible and id(sp) in self._dyn_spike_plans:
                spikes.append(self._dyn_spike_plans[id(sp)])
        self._active_plan_spikes = spikes

    def _reclaim_redundant_traps(self) -> None:
        # revert any far-away active traps first, then hide them to free pool slots
        far_dist = float(self._get_level_intensity()["relocate_far_dist"])
        p_pos = self.player.position
        plans_changed = False

        for sp in self._get_all_dyn_spikes():
            if not sp.visible or sp.always_extended or sp.role == "button":
                continue
            if sp.position.distance_to(p_pos) <= far_dist:
                continue
            if sp.state in ("TELEGRAPH", "EXTENDED"):
                sp.retract()
            elif sp.state == "RETRACTED" and sp._anim_kind == "":
                sp.visible = False
                self._dyn_spike_plans.pop(id(sp), None)
                plans_changed = True

        for wl in self._get_all_dyn_walls():
            if not wl.visible or wl.role == "button":
                continue
            if wl.home_position.distance_to(p_pos) <= far_dist:
                continue
            if wl.position.distance_to(p_pos) <= far_dist * 0.85:
                continue
            if wl.state in ("TELEGRAPH", "MOVING", "SHIFTED"):
                wl.slide_home()
            elif wl.state == "IDLE":
                wl.visible = False
                self._dyn_wall_plans.pop(id(wl), None)
                plans_changed = True

        for fl in self._get_all_dyn_floors():
            if not fl.visible or fl.role == "button":
                continue
            if fl.position.distance_to(p_pos) <= far_dist:
                continue
            if fl.state in ("TELEGRAPH", "OPEN"):
                fl.restore()
            elif fl.state == "SOLID" and fl._anim_kind == "":
                old_h = self._dyn_floor_plans.pop(id(fl), None)
                if old_h is not None and old_h.get("carve", False):
                    for dc in range(int(old_h["width"])):
                        cc = int(old_h["col"]) + dc
                        rr = int(old_h["row"])
                        while rr < ROWS and (cc, rr) in self._base_solid_cells:
                            self._live_solid_cells.add((cc, rr))
                            rr += 1
                    self._baked_arena_dirty = True
                fl.visible = False
                plans_changed = True

        if plans_changed:
            self._sync_active_plans()

    def _valid_relocation(self, kind: str, site: dict[str, Any]) -> bool:
        plans = self._active_plan_holes, self._active_plan_walls, self._active_plan_spikes
        if kind == "spike":
            if self._spike_overlaps_invalid(site, *plans):
                return False
            area = site["rect"]
        elif kind == "wall":
            if self._wall_overlaps_holes_or_walls(site, *plans):
                return False
            area = self._wall_swept_rect(site)
        else:
            if self._hole_overlaps_invalid(site, *plans):
                return False
            hw = float(site["width"]) * 20
            area = RectF(site["pos"].x - hw, site["pos"].y - 22, hw * 2, 44)
        return not area.intersects(self.player.aabb.grow(12)) and not self._cand_overlaps_dynamic_world(area)

    def _maybe_relocate_traps_near_player(self) -> None:
        self._reclaim_redundant_traps()
        if self._relocate_timer > 0.0:
            return
        if abs(self.player.velocity.x) < 25.0 and abs(self.player.velocity.y) < 25.0:
            return

        intensity = self._get_level_intensity()
        min_ahead = float(intensity["relocate_min_ahead"])
        max_ahead = float(intensity["relocate_max_ahead"])
        reloc_cd = float(intensity["relocate_cooldown"])
        lvl_range_mult = float(intensity["range_mult"])
        lvl_tel_mult = float(intensity["telegraph_mult"])

        p_pos = self.player.position
        pred = self.predictor.predicted_pos_at(0.38)
        dir_x = 1.0 if self.player.velocity.x >= 0.0 else -1.0

        # collect any free (hidden) slots from the pool to form near the player
        free_slots: list[tuple[str, Any]] = []
        for sp in self._get_all_dyn_spikes():
            if not sp.visible and not sp.always_extended and sp.role != "button":
                free_slots.append(("spike", sp))
                break
        for wl in self._get_all_dyn_walls():
            if not wl.visible and wl.role != "button":
                free_slots.append(("wall", wl))
                break
        for fl in self._get_all_dyn_floors():
            if not fl.visible and fl.role != "button":
                free_slots.append(("hole", fl))
                break

        if not free_slots:
            return

        slots = dict(free_slots)
        sites: dict[str, list[tuple[float, dict[str, Any]]]] = {}
        for kind in slots:
            sites[kind] = []
            for raw in self._arena_candidates.get(kind + "s", []):
                pos = raw["pos"]
                distance = pos.distance_to(pred)
                if pos.distance_to(p_pos) < min_ahead or distance > max_ahead:
                    continue
                if kind == "hole" and abs(pos.x - p_pos.x) < min_ahead:
                    continue
                if not self._valid_relocation(kind, raw):
                    continue
                ahead = (pos.x - p_pos.x) * dir_x > 25
                repeated = int(raw["col"]) in self._recent_reloc_cols[-3:]
                base = 0.35 * (1 - distance / max_ahead) + 0.20 * ahead - 0.10 * repeated
                sites[kind].append((base, raw))

        ranked = self.team.rank_sites(self._observation(pred), sites)
        if not ranked:
            self._relocate_timer = 0.45
            return

        extra_rects = self._collect_platform_and_stair_rects()
        check_origin = self.player.position if self.player.on_floor else self.predictor.predicted_landing
        if check_origin.distance_to(p_pos) > 220.0:
            check_origin = self.player.spawn_position

        budget_deferred = False
        for best_kind, cand in ranked:
            best_trap = slots[best_kind]
            new_cand = dict(cand)
            test_holes = list(self._active_plan_holes)
            test_walls = list(self._active_plan_walls)
            test_spikes = list(self._active_plan_spikes)

            if best_kind == "spike":
                test_spikes.append(new_cand)
            elif best_kind == "wall":
                test_walls.append(new_cand)
            else:
                test_holes.append(new_cand)

            verify = self._cached_find_solvable_path(
                test_holes,
                test_walls,
                test_spikes,
                check_origin,
                extra_rects,
            )
            if verify is None:
                budget_deferred = True
                break
            self._last_verify_ms = float(verify["elapsed_ms"])
            if not verify["solvable"]:
                self.team.events.append((self._sim_time, "gate", f"Rejected {best_kind} site"))
                continue

            self.team.placed_at(self._sim_time, best_kind, cand["pos"])
            best_trap.group_id = "roaming"
            if best_kind == "spike":
                ts_range_mult = float(self._active_spike_arm.get("range_mult", 1.0))
                ts_tel_mult = float(self._active_spike_arm.get("telegraph_mult", 1.0))
                new_cand["group_id"] = best_trap.group_id
                new_cand["role"] = "primary"
                best_trap.visible = True
                best_trap.configure_and_reset(
                    new_cand["pos"],
                    int(new_cand["dir"]),
                    int(new_cand["span"]),
                    str(best_trap.group_id),
                    "primary",
                    clamp(float(new_cand["trigger_range"]) * ts_range_mult * lvl_range_mult, 92.0, 225.0),
                    clamp(float(new_cand.get("telegraph", 0.28)) * ts_tel_mult * lvl_tel_mult, 0.15, 0.34),
                    False,
                )
                self._dyn_spike_plans[id(best_trap)] = new_cand
                self._notify_agent_taunt(AgentType.SPIKE, "surprise", new_cand["pos"])
            elif best_kind == "wall":
                ga_range_mult = float(self._active_wall_genome.get("range_mult", 1.0))
                ga_tel_scale = float(self._active_wall_genome.get("telegraph_scale", 1.0))
                new_cand["group_id"] = best_trap.group_id
                new_cand["role"] = "primary"
                best_trap.visible = True
                best_trap.configure_and_reset(
                    new_cand["pos"],
                    new_cand["move_offset"],
                    int(new_cand["w_tiles"]),
                    int(new_cand["h_tiles"]),
                    str(best_trap.group_id),
                    "primary",
                    clamp(float(new_cand["trigger_range"]) * ga_range_mult * lvl_range_mult, 105.0, 260.0),
                    clamp(float(new_cand["telegraph"]) * ga_tel_scale * lvl_tel_mult, 0.15, 0.34),
                    0.0,
                )
                self._dyn_wall_plans[id(best_trap)] = new_cand
                self._notify_agent_taunt(AgentType.WALL, "surprise", new_cand["pos"])
            else:
                depth = 1
                if new_cand.get("carve", False):
                    max_depth = 1
                    for dc in range(int(new_cand["width"])):
                        cc = int(new_cand["col"]) + dc
                        rr = int(new_cand["row"])
                        col_depth = 0
                        while rr < ROWS and (cc, rr) in self._base_solid_cells:
                            self._live_solid_cells.discard((cc, rr))
                            rr += 1
                            col_depth += 1
                        max_depth = max(max_depth, col_depth)
                    depth = max_depth
                new_cand["group_id"] = best_trap.group_id
                new_cand["role"] = "primary"
                best_trap.visible = True
                best_trap.configure_and_reset(
                    new_cand["pos"],
                    int(new_cand["width"]),
                    str(best_trap.group_id),
                    "primary",
                    95.0 * lvl_range_mult,
                    clamp(0.27 * lvl_tel_mult, 0.16, 0.30),
                    True,
                    depth,
                )
                self._dyn_floor_plans[id(best_trap)] = new_cand
                self._notify_agent_taunt(AgentType.HOLE, "surprise", new_cand["pos"])

            self._sync_active_plans()
            self._recent_reloc_cols.append(int(new_cand["col"]))
            self._recent_reloc_cols = self._recent_reloc_cols[-6:]
            if best_kind == "hole":
                self._baked_arena_dirty = True
            self._coord_approved += 1
            self._relocate_timer = reloc_cd
            return

        if budget_deferred:
            return
        self._coord_vetoed += 1
        self._relocate_timer = 0.55

    def _evaluate_coordinated_traps(self) -> None:
        self._maybe_relocate_traps_near_player()
        p_pos = self.player.position

        # Pressure tracks actual proximity, independent of which proposal won.
        for sp in self.spikes:
            if sp.visible and not sp.always_extended and sp.role != "button" and sp.state == "EXTENDED":
                if id(sp) not in self._spike_pressured_ids and p_pos.distance_to(sp.position) < 62.0:
                    self._spike_pressured_ids.add(id(sp))
                    self._attempt_spike_pressures += 1
        for wl in self.walls:
            if wl.visible and wl.role != "button" and wl.state in ("SHIFTED", "MOVING"):
                if id(wl) not in self._wall_pressured_ids and p_pos.distance_to(wl.position) < 78.0:
                    self._wall_pressured_ids.add(id(wl))
                    self._attempt_wall_pressures += 1

        if self._sim_time >= self.team.next_vote:
            self._run_trap_auction()

        # 4. Stair Manipulators (MCTS + Fairness Gate)
        for st in self.stairs:
            if not st.visible or not st.can_reconfigure():
                continue
            if p_pos.distance_to(st.position) <= st.trigger_range:
                mcts_res = AdaptiveAIBrain.mcts_select_stair_config(
                    st.position, st.active_config_id, self.predictor, 20, self.rng
                )
                raw_visits = mcts_res.get("action_visits")
                if isinstance(raw_visits, list) and raw_visits:
                    self._last_stair_visits = [int(v) for v in raw_visits]
                cand_cfg = mcts_res["config"]
                if not self._is_stair_config_safe_runtime(st, cand_cfg):
                    self._coord_vetoed += 1
                    continue
                test_rects = self._collect_platform_and_stair_rects(st, cand_cfg)
                verify = self._cached_find_solvable_path(
                    self._active_plan_holes,
                    self._active_plan_walls,
                    self._active_plan_spikes,
                    self.player.spawn_position,
                    test_rects,
                )
                if verify is None:
                    break
                self._last_verify_ms = float(verify["elapsed_ms"])
                if verify["solvable"]:
                    self._coord_approved += 1
                    self._path_verified = True
                    self.verified_path_points = list(verify["path_points"])
                    if self.game_state.bot_player_enabled and self.rl_policy is None:
                        self.bot_player.set_path(self.verified_path_points, current_pos=self.player.position)
                    st.request_config(mcts_res)
                    self._notify_agent_taunt(AgentType.WALL, "surprise", st.position)
                else:
                    self._coord_vetoed += 1

    def _observation(self, predicted: Vec2) -> Observation:
        return Observation(
            self._sim_time, self.player.position, self.player.velocity, predicted,
            self.predictor.predicted_landing if self.predictor.has_landing else None,
            self.predictor.is_airborne, self._tactic_profile,
            float(self._active_spike_arm.get("air_bias", 0)),
            float(self._active_wall_genome.get("combo_weight", 1)),
        )

    def _run_trap_auction(self) -> None:
        leads = {
            "hole": 0.16,
            "spike": float(self._active_spike_arm.get("lead_time", 0.16)),
            "wall": float(self._active_wall_genome.get("lead_time", 0.16)),
        }
        observations = {
            kind: self._observation(self.predictor.predicted_pos_at(lead)) for kind, lead in leads.items()
        }
        traps = {"hole": self.floors, "spike": self.spikes, "wall": self.walls}
        bid = self.team.decide(observations, traps, self._path_verified)
        if bid is None:
            return
        bid.trap.trigger(bid.warning)
        if bid.trap.state != "TELEGRAPH":
            return
        self.team.commit(self._sim_time, bid)
        agent = AgentType[bid.kind.upper()]
        self._notify_agent_taunt(agent, "combo" if bid.partner else "trap", bid.trap.position)
        if bid.partner or self.gravity_on_laugh:
            self._maybe_laugh_and_flip(False)

    def _on_helper_button_pressed(self, group_id: str, _npc: HelperNPC) -> None:
        self.game_state.post_agent_feed("Friendly Bot", "Oops! Pressed the trap switch!", (71, 204, 173))
        idx = 0
        for sp in self.spikes:
            if sp.visible and sp.group_id == group_id:
                sp.trigger(0.25 + float(idx) * 0.14)
                idx += 1
        for wl in self.walls:
            if wl.visible and wl.group_id == group_id:
                wl.trigger(0.26)
        for fl in self.floors:
            if fl.visible and fl.group_id == group_id:
                fl.trigger(0.28)
        self._maybe_laugh_and_flip(True)

    def _on_floor_step_triggered(self, fl: TrapFloor) -> None:
        if not self.player.is_dead:
            self._notify_agent_taunt(AgentType.HOLE, "trap", fl.position)

    def _on_portal_dodged(self, portal: ExitPortal) -> None:
        nearest = self._find_nearest_agent(portal.position, None)
        if nearest is not None and not nearest.is_confused:
            nearest.taunt_trap("surprise", True, 1.75)

    def _finish_team(self, *, cleared: bool) -> None:
        hit = self.team.finish(self._sim_time, None if cleared else self._death_source)
        opponent = self.team.opponent
        self.team.opponent = None
        if opponent and opponent.engaged and not self.game_state.bot_player_enabled:
            level = self.game_state.ai_memory.get(str(self.level_number))
            if level is not None:
                level["opponent"] = opponent.finish(self._sim_time, hit, cleared)

    def _on_portal_cleared(self, portal: ExitPortal) -> None:
        self._finish_team(cleared=True)
        self.last_cleared_portal_pos = portal.position
        if self.vault_fx:
            self.vault_fx.clear = (portal.position.x, portal.position.y, -1 if portal.is_inverted else 1)
        self.player.is_locked = True
        self.player.velocity = Vec2(0.0, 0.0)
        getattr(self.game_state, "save_ai_memory", lambda: None)()
        for cb in self.on_level_cleared:
            cb()

    def _notify_agent_taunt(
        self, a_type: AgentType, category: str, action_pos: Vec2 = Vec2(0.0, 0.0)
    ) -> None:
        for ag in self.agents:
            if ag.agent_type == a_type and not ag.is_confused:
                if action_pos != Vec2(0.0, 0.0):
                    target = Vec2(
                        clamp(action_pos.x, 115.0, 1165.0), clamp(action_pos.y - 145.0, 195.0, 440.0)
                    )
                    for other in self.agents:
                        if other is ag:
                            continue
                        if (
                            abs(target.x - other.position.x) < 155.0
                            and abs(target.y - other.position.y) < 115.0
                        ):
                            if target.y - 115.0 >= 195.0:
                                target = Vec2(target.x, target.y - 115.0)
                            else:
                                shift = 165.0 if target.x < 920.0 else -165.0
                                target = Vec2(clamp(target.x + shift, 115.0, 1165.0), target.y)
                    ag.relocate_to(target, "", 1.50)
                ag.taunt_trap(category, False, 1.65)

    def _find_agent_by_type(self, a_type: AgentType) -> TrapAgent | None:
        for ag in self.agents:
            if ag.agent_type == a_type:
                return ag
        return None

    def _find_nearest_agent(self, pos: Vec2, exclude: TrapAgent | None) -> TrapAgent | None:
        best: TrapAgent | None = None
        best_d = 999999.0
        for ag in self.agents:
            if ag is exclude or ag.is_confused:
                continue
            d = ag.position.distance_to(pos)
            if d < best_d:
                best_d = d
                best = ag
        return best

    def _maybe_laugh_and_flip(self, force_laugh: bool = False) -> None:
        if self._laugh_cooldown > 0.0 or self._rewind_lock > 0.0 or not self.agents:
            return
        pool = [ag for ag in self.agents if not ag.is_confused and ag.can_taunt()]
        if not pool:
            if not force_laugh and not (self.gravity_on_laugh and self._gravity_cooldown <= 0.0):
                return
            pool = [ag for ag in self.agents if not ag.is_confused]
        if not pool:
            return

        self._laugh_cooldown = 2.6
        chosen = self.rng.choice(pool)
        if self.gravity_on_laugh and self._gravity_cooldown <= 0.0 and not self.player.is_dead:
            self._gravity_cooldown = 3.1
            chosen.laugh_gravity_flip()
            self._trigger_gravity_flip(chosen.agent_name)
        else:
            chosen.laugh("", True)

    def _trigger_gravity_flip(self, agent_label: str) -> None:
        self._grav_banner_text = f"{agent_label.upper()} LAUGHED — GRAVITY FLIPPING!"
        self._grav_banner_visible = True
        reduce_flash = bool(getattr(self.game_state, "reduce_flash_enabled", False))
        self._grav_flash_alpha = 0.11 if reduce_flash else 0.26
        self.audio.play_sfx("telegraph", 0.0)

        def _flip() -> None:
            if self.player.is_dead:
                return
            new_dir = -self.player.gravity_dir
            self.player.set_gravity_dir(new_dir)
            if self.game_state.bot_player_enabled:
                self._repath_bot_from_current(force=True)
            self.audio.play_sfx("gravity", 0.04)
            trauma = 0.25 if bool(getattr(self.game_state, "reduce_flash_enabled", False)) else 0.50
            self.add_shake_trauma(trauma)
            self.game_state.post_agent_feed(
                "Gravity Flip!",
                "Upside-down!" if new_dir < 0 else "Right-side up!",
                (214, 107, 245),
            )

        def _hide() -> None:
            self._grav_banner_visible = False

        self._schedule(0.32, _flip)
        self._schedule(1.27, _hide)

    def _repath_bot_from_current(self, force: bool = False) -> None:
        if self.rl_policy is not None:
            return
        if not force and self._bot_repath_cd > 0.0:
            return
        self._bot_repath_cd = 0.65
        self.bot_player.needs_repath = False
        extra_rects = self._collect_platform_and_stair_rects()
        verify = LevelSolvabilityChecker.find_path_from_current(
            self._base_solid_cells,
            self._active_plan_holes,
            self._active_plan_walls,
            self._active_plan_spikes,
            self.player.position,
            self._goal_positions,
            self.player.gravity_dir,
            extra_rects,
        )
        self._last_verify_ms = float(verify["elapsed_ms"])
        if verify["solvable"] and verify["path_points"]:
            self.verified_path_points = list(verify["path_points"])
            self.bot_player.set_path(self.verified_path_points, current_pos=self.player.position)

    def _on_player_died(self, reason: str) -> None:
        if reason == "pit":
            self._death_source = next((
                fl for fl in self.floors if fl.visible and fl.state == "OPEN"
                and fl.solid_rect.left <= self.player.position.x <= fl.solid_rect.right
                and 0 <= (self.player.position.y - fl.position.y) * self.player.gravity_dir <= 200
            ), None)
        elif reason == "wall":
            self._death_source = next((
                wl for wl in self.walls if wl.visible and wl.state in ("MOVING", "MOVING_HOME")
                and wl.solid_rect.grow(4).intersects(self.player.aabb)
            ), None)
        self._finish_team(cleared=False)
        self.game_state.record_death()
        self.game_state.clear_temp_gears()

        level_mem = AdaptiveAIBrain.ensure_level_memory(
            self.game_state.ai_memory, self.level_number, self.rng
        )
        if reason == "spike":
            AdaptiveAIBrain.reward_spike_arm(level_mem, 1.0)
        elif self._attempt_spike_pressures > 0:
            AdaptiveAIBrain.reward_spike_arm(level_mem, 0.45)
        else:
            AdaptiveAIBrain.reward_spike_arm(level_mem, -0.35)

        wall_fit = 0.25 + float(self._attempt_wall_pressures) * 0.45 + (1.2 if reason == "wall" else 0.0)
        AdaptiveAIBrain.record_wall_fitness_and_evolve(level_mem, wall_fit, self.rng)
        getattr(self.game_state, "save_ai_memory", lambda: None)()

        if self.particles is not None:
            burst_y = self.player.position.y - 23.0 * float(self.player.gravity_dir)
            death_col = (214, 107, 245) if self.player.gravity_dir < 0 else (242, 92, 79)
            self.particles.emit_death(Vec2(self.player.position.x, burst_y), color=death_col, count=18)
        self.trigger_feedback("large")
        if reason == "pit" and self.vault_fx:
            self.vault_fx.pit = (self.player.position.x, 1 if self.player.position.y > 0 else -1)
        if reason == "pit":
            self.game_state.post_agent_feed("Hole Agent", "Watch that bottomless drop!", (245, 158, 51))
        else:
            self.game_state.post_agent_feed(
                "Spike Agent", "Haha! Timing logged! ...Wait, rewind?!", (242, 92, 79)
            )

        if self.agents:
            responsible: TrapAgent | None = None
            if reason == "spike":
                responsible = self._find_agent_by_type(AgentType.SPIKE)
            elif reason == "wall":
                responsible = self._find_agent_by_type(AgentType.WALL)
            elif reason == "pit":
                for wl in self.walls:
                    if (
                        wl.visible
                        and wl.state != "IDLE"
                        and wl.position.distance_to(self.player.position) < 120.0
                    ):
                        responsible = self._find_agent_by_type(AgentType.WALL)
                        break
                if responsible is None:
                    responsible = self._find_agent_by_type(AgentType.HOLE)
            if responsible is None:
                responsible = self._find_nearest_agent(self.player.position, None) or self.rng.choice(
                    self.agents
                )

            responsible.laugh_on_kill(False)
            buddy = self._find_nearest_agent(self.player.position, responsible)
            if buddy is not None and buddy.position.distance_to(self.player.position) < 235.0:
                buddy.taunt_trap("surprise", False, 1.55)

        def _do_respawn() -> None:
            if self.vault_fx:
                self.vault_fx.reset()
            self.player.respawn()
            self.game_state.attempt_count += 1
            self.plan_collective_ambush(True)

        def _rebuild_after_rewind() -> None:
            self.trigger_rewind_confusion(play_sound=False)
            _do_respawn()

        if self.on_respawn is None:
            self._schedule(0.55, self.trigger_rewind_confusion)
            self._schedule(1.10, _do_respawn)
        else:
            self.on_respawn(_rebuild_after_rewind)

    def trigger_rewind_confusion(self, play_sound: bool = True) -> None:
        self._rewind_lock = 1.55
        self._grav_banner_visible = False
        if play_sound:
            self.audio.play_sfx("rewind", 0.03)
        for ag in self.agents:
            ag.enter_rewind_confusion(1.65)
        for sp in self.spikes:
            if sp.visible:
                sp.rewind_reset()
        for wl in self.walls:
            if wl.visible:
                wl.rewind_reset()
        for fl in self.floors:
            if fl.visible:
                fl.rewind_reset()
        for pl in self.platforms:
            if pl.visible:
                pl.rewind_reset()
        for st in self.stairs:
            if st.visible:
                st.rewind_reset()
        for npc in self.helper_npcs:
            npc.rewind_reset()
        for gear in self.golden_gears:
            gear.rewind_reset()
        self.game_state.post_agent_feed(
            "Time Rewind", "Agents adapting — computing new fair ambush!", (97, 204, 245)
        )

    def get_agent_traps(self, a_type: AgentType) -> list[Any]:
        return self._agent_assigned_traps.get(a_type, [])

    def get_debug_telemetry(self) -> dict[str, Any]:
        level_mem = AdaptiveAIBrain.ensure_level_memory(
            self.game_state.ai_memory, self.level_number, self.rng
        )
        plat_mode = "PATROL"
        for pl in self.platforms:
            if pl.visible:
                plat_mode = pl.fuzzy_mode
                if plat_mode != "PATROL":
                    break
        stair_cfg = "Full Steps"
        stair_score = 0.0
        for st in self.stairs:
            if st.visible:
                stair_cfg = st.active_config_name
                stair_score = st.last_mcts_score
                break

        raw_arms = level_mem.get("spike_arms", [])
        active_arm_idx = int(level_mem.get("active_spike_arm", 0))
        spike_arms_out: list[dict[str, Any]] = []
        for idx, meta in enumerate(AdaptiveAIBrain.SPIKE_ARMS):
            arm_mem = raw_arms[idx] if idx < len(raw_arms) else {}
            spike_arms_out.append(
                {
                    "name": str(meta.get("name", f"Arm{idx}")),
                    "alpha": float(arm_mem.get("alpha", 1.2)),
                    "beta": float(arm_mem.get("beta", 1.2)),
                    "pulls": int(arm_mem.get("pulls", 0)),
                    "hits": int(arm_mem.get("hits", 0)),
                    "active": idx == active_arm_idx,
                }
            )

        raw_hist = level_mem.get("wall_fitness_history")
        if isinstance(raw_hist, list) and raw_hist:
            wall_fitness_history = [float(v) for v in raw_hist]
        else:
            wall_fitness_history = [float(level_mem.get("wall_best_fitness", 0.5))]

        wall_genome = {
            "range_mult": float(self._active_wall_genome.get("range_mult", 1.0)),
            "telegraph_scale": float(self._active_wall_genome.get("telegraph_scale", 1.0)),
            "combo_weight": float(self._active_wall_genome.get("combo_weight", 1.0)),
            "lead_time": float(self._active_wall_genome.get("lead_time", 0.16)),
        }

        fz = self._last_fuzzy_decision
        fuzzy_out = {
            "mode": str(fz.get("mode", plat_mode)),
            "mu_land": float(fz.get("mu_land_close", 0.0)),
            "mu_air": float(fz.get("mu_airborne", 0.0)),
            "mu_near": float(fz.get("mu_player_near", 0.0)),
            "disrupt": float(fz.get("disrupt_rule", fz.get("disrupt_strength", 0.0))),
        }

        expected_cfgs = len(AdaptiveAIBrain.STAIR_CONFIGS)
        stair_visits = [int(v) for v in self._last_stair_visits[:expected_cfgs]]
        if len(stair_visits) < expected_cfgs:
            stair_visits.extend([0] * (expected_cfgs - len(stair_visits)))

        kalman_out = {
            "vx": float(self.predictor.est_vel.x),
            "vy": float(self.predictor.est_vel.y),
            "has_landing": bool(self.predictor.has_landing),
            "ttl": float(self.predictor.time_to_landing),
            "gain_pos": float(getattr(self.predictor, "kalman_gain_pos", 0.0)),
            "innovation_px": float(getattr(self.predictor, "innovation_px", 0.0)),
        }

        return {
            "strategy": self._strategy_name,
            "path_verified": self._path_verified,
            "wall_gen": int(level_mem.get("wall_gen", 1)),
            "wall_fit": float(level_mem.get("wall_best_fitness", 0.5)),
            "spike_arm": str(self._active_spike_arm.get("name", "Ambush")),
            "spike_sample": float(level_mem.get("last_spike_sample", 0.5)),
            "platform_mode": plat_mode,
            "stair_config": stair_cfg,
            "stair_score": stair_score,
            "approved": self._coord_approved,
            "vetoed": self._coord_vetoed,
            "verify_ms": self._last_verify_ms,
            "team": self.team.snapshot(),
            "bot_status": self.bot_player.status_text,
            "spike_arms": spike_arms_out,
            "wall_fitness_history": wall_fitness_history,
            "wall_genome": wall_genome,
            "fuzzy": fuzzy_out,
            "stair_visits": stair_visits,
            "kalman": kalman_out,
        }

    # ------------------------------------------------------------------
    # RENDERING
    # ------------------------------------------------------------------
    def _deoverlap_agent_bubbles(self) -> None:
        visible_agents = [ag for ag in self.agents if ag.speech_bubble.visible]
        if not visible_agents:
            return
        pad_x = 8.0
        pad_y = 6.0

        # Pass 1: Nudge bubbles clear of sibling agent sprites, gears, and moving platforms
        for idx, ag in enumerate(visible_agents):
            bi = ag.speech_bubble
            ri = bi.get_screen_rect()
            obstacles: list[RectF] = []
            for other_idx, other in enumerate(self.agents):
                if other is ag:
                    continue
                obstacles.append(RectF(other.position.x - 28.0, other.position.y - 26.0, 56.0, 52.0))
            for g in self.golden_gears:
                if not getattr(g, "collected", False) and getattr(g, "visible", True):
                    obstacles.append(RectF(g.position.x - 18.0, g.position.y - 18.0, 36.0, 36.0))
            for pl in self.platforms:
                if getattr(pl, "visible", True):
                    obstacles.append(RectF(pl.position.x - 52.0, pl.position.y - 14.0, 104.0, 28.0))

            for obs in obstacles:
                if not ri.intersects(obs):
                    continue
                # Prefer nudging upward above obstacle; if too close to top HUD, nudge below
                up_top = obs.top - ri.h - pad_y
                if up_top >= bi.SAFE_TOP:
                    bi.set_screen_rect_pos(ri.left, up_top, ag.position)
                else:
                    bi.set_screen_rect_pos(ri.left, obs.bottom + pad_y, ag.position)
                ri = bi.get_screen_rect()

        if len(visible_agents) < 2:
            return

        # Pass 2: Pairwise bubble-vs-bubble separation (guarantees zero bubble overlaps)
        visible_agents.sort(
            key=lambda ag: (
                ag.speech_bubble.get_screen_rect().center.y,
                ag.speech_bubble.get_screen_rect().center.x,
            )
        )
        for _ in range(4):
            moved = False
            for i in range(len(visible_agents)):
                bi = visible_agents[i].speech_bubble
                ri = bi.get_screen_rect()
                for j in range(i + 1, len(visible_agents)):
                    bj = visible_agents[j].speech_bubble
                    rj = bj.get_screen_rect()
                    ix0 = max(ri.left - pad_x * 0.5, rj.left - pad_x * 0.5)
                    ix1 = min(ri.right + pad_x * 0.5, rj.right + pad_x * 0.5)
                    iy0 = max(ri.top - pad_y * 0.5, rj.top - pad_y * 0.5)
                    iy1 = min(ri.bottom + pad_y * 0.5, rj.bottom + pad_y * 0.5)
                    if ix1 <= ix0 or iy1 <= iy0:
                        continue
                    overlap_h = iy1 - iy0
                    overlap_w = ix1 - ix0
                    # Prefer separating vertically; fall back to horizontal if vertical hits edge
                    bi_top_new = ri.top - overlap_h * 0.5
                    bj_top_new = rj.top + overlap_h * 0.5
                    bi.set_screen_rect_pos(ri.left, bi_top_new, visible_agents[i].position)
                    bj.set_screen_rect_pos(rj.left, bj_top_new, visible_agents[j].position)
                    ri_after = bi.get_screen_rect()
                    rj_after = bj.get_screen_rect()
                    if (
                        ri_after.bottom + pad_y * 0.5 > rj_after.top - pad_y * 0.5
                        and ri_after.right + pad_x * 0.5 > rj_after.left - pad_x * 0.5
                        and rj_after.right + pad_x * 0.5 > ri_after.left - pad_x * 0.5
                    ):
                        # Push apart vertically by full remaining overlap downward first, else horizontally
                        rem = (ri_after.bottom + pad_y) - rj_after.top
                        bj.set_screen_rect_pos(rj_after.left, rj_after.top + rem, visible_agents[j].position)
                        rj_check = bj.get_screen_rect()
                        if rj_check.top < ri_after.bottom + pad_y * 0.5:
                            push_x = (overlap_w + pad_x) * 0.5
                            if ri_after.center.x <= rj_check.center.x:
                                bi.set_screen_rect_pos(
                                    ri_after.left - push_x, ri_after.top, visible_agents[i].position
                                )
                                bj.set_screen_rect_pos(
                                    rj_check.left + push_x, rj_check.top, visible_agents[j].position
                                )
                            else:
                                bi.set_screen_rect_pos(
                                    ri_after.left + push_x, ri_after.top, visible_agents[i].position
                                )
                                bj.set_screen_rect_pos(
                                    rj_check.left - push_x, rj_check.top, visible_agents[j].position
                                )
                    ri = bi.get_screen_rect()
                    moved = True
            if not moved:
                break

    def _get_baked_arena(self) -> pygame.Surface:
        if self._baked_arena_surf is None or self._baked_arena_dirty:
            surf = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
            if not self.assets.headless and pygame.display.get_surface() is not None:
                surf = surf.convert()
            bg = self.assets.get_scaled("backgrounds/clockwork_vault.png", VIEWPORT_W, VIEWPORT_H)
            # The painted plate already carries the first hall's warm light.
            surf.blit(bg if self.theme.level_number == 1 else apply_stage_theme_to_bg(bg, self.theme), (0, 0))
            draw_arena(surf, self.assets, self._live_solid_cells)
            self._baked_arena_surf = surf
            self._baked_arena_dirty = False
        return self._baked_arena_surf

    def render(self, surface: pygame.Surface) -> None:
        ox = int(round(-self.camera_offset.x))
        oy = int(round(-self.camera_offset.y))
        target = surface
        if ox != 0 or oy != 0:
            if self._shake_scratch_surf is None:
                self._shake_scratch_surf = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
            target = self._shake_scratch_surf

        # Baked background + static solid tiles
        target.blit(self._get_baked_arena(), (0, 0))

        for fl in self.floors:
            fl.render(target, self.assets)
        for wl in self.walls:
            wl.render(target, self.assets)
        for pl in self.platforms:
            pl.render(target, self.assets)
        for st in self.stairs:
            st.render(target, self.assets)
        for sp in self.spikes:
            sp.render(target, self.assets)

        for portal in self.exit_portals:
            portal.render(target, self.assets)
        for gear in self.golden_gears:
            if not self.vault_fx or not gear.collected:
                gear.render(target, self.assets)
        for npc in self.helper_npcs:
            npc.render(target, self.assets)

        if self.vault_fx:
            self.vault_fx.render(target, self)
        self.player.render(target, self.assets, ghosts=self.vault_fx is None)

        if self.particles is not None:
            self.particles.render(target, bursts=self.vault_fx is None or self.player.is_dead)

        for ag in self.agents:
            ag.render(target, self.assets)
        self._deoverlap_agent_bubbles()
        for ag in self.agents:
            ag.render_bubble(target, self.assets)

        if target is not surface:
            surface.fill((20, 25, 36))
            surface.blit(target, (ox, oy))

        # Persistent subtle violet antigravity cues while inverted
        if self.player.gravity_dir < 0:
            render_antigravity_cues(
                surface,
                VIEWPORT_W,
                VIEWPORT_H,
                self._fx_time,
                self.theme.gravity_glow_rgb,
            )

        # Gravity flash + banner
        if self._grav_flash_alpha > 0.01:
            if self._grav_flash_surf is None:
                self._grav_flash_surf = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
            self._grav_flash_surf.fill((173, 64, 235, int(clamp(self._grav_flash_alpha, 0.0, 1.0) * 255)))
            surface.blit(self._grav_flash_surf, (0, 0))

        if self._grav_banner_visible and self._grav_banner_text:
            font = self.assets.get_font("display", 28)
            outline = font.render(self._grav_banner_text, True, (36, 20, 56))
            main_txt = font.render(self._grav_banner_text, True, (255, 235, 89))
            cx, cy = VIEWPORT_W // 2, 110
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, 2)):
                surface.blit(outline, outline.get_rect(center=(cx + dx, cy + dy)))
            surface.blit(main_txt, main_txt.get_rect(center=(cx, cy)))
