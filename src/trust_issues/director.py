"""Collective Trap Squad AI Director orchestrating negotiation, fairness, and gameplay."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Any, Callable

import pygame

from .ai import AdaptiveAIBrain, BotPlayer, LevelSolvabilityChecker, PlayerPredictor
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
from .math_utils import RectF, Vec2, clamp, lerpf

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
    ) -> None:
        self.level_number = level_number
        self.game_state = game_state
        self.audio = audio
        self.assets = assets
        self.rng = rng or random.Random()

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
        self.player = PlayerExplorer(
            Vec2(float(spawn_raw[0]), float(spawn_raw[1])),
            game_state=self.game_state,
            audio=self.audio,
        )
        self.player.on_died.append(self._on_player_died)

        self.exit_portals: list[ExitPortal] = []
        self._goal_positions: list[Vec2] = []
        self.on_level_cleared: list[Callable[[], None]] = []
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
        self.bot_player = BotPlayer()
        self.verified_path_points: list[Vec2] = []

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
        self._attempt_spike_pressures: int = 0
        self._attempt_wall_pressures: int = 0
        self._spike_pressured_ids: set[int] = set()
        self._wall_pressured_ids: set[int] = set()

        self._coord_cooldown: float = 0.0
        self._laugh_cooldown: float = 0.0
        self._gravity_cooldown: float = 0.0
        self._rewind_lock: float = 0.0
        self._shake_strength: float = 0.0
        self.camera_offset: Vec2 = Vec2(0.0, 0.0)
        self._grav_flash_alpha: float = 0.0
        self._grav_banner_text: str = ""
        self._grav_banner_visible: bool = False

        self._prev_hole_cols: list[int] = []
        self._prev_wall_cols: list[int] = []
        self._prev_spike_cols: list[int] = []
        self._agent_assigned_traps: dict[AgentType, list[Any]] = {}
        self._pending_timers: list[list[Any]] = []

        self.plan_collective_ambush(False)
        self.on_bot_player_toggled(self.game_state.bot_player_enabled)

    def _ensure_trap_pools(self) -> None:
        while len(self._scene_dyn_floors) + len(self._pool_floors) < 2:
            fl = TrapFloor(audio=self.audio)
            fl.on_step_triggered.append(self._on_floor_step_triggered)
            self._pool_floors.append(fl)
            self.floors.append(fl)

        while len(self._scene_dyn_walls) + len(self._pool_walls) < 2:
            wl = TrapWall(audio=self.audio)
            self._pool_walls.append(wl)
            self.walls.append(wl)

        while len(self._scene_dyn_spikes) + len(self._pool_spikes) < 3:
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
        self.player.bot_controlled = enabled
        if not enabled:
            self.player.set_bot_input(0.0, False, False, False)
        if enabled:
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

    # ------------------------------------------------------------------
    # COLLECTIVE AGENT NEGOTIATION + PER-DECISION SOLVABILITY GATE
    # ------------------------------------------------------------------
    def plan_collective_ambush(self, from_respawn: bool) -> None:
        self._live_solid_cells = set(self._base_solid_cells)

        strategies = ["Vault-Into-Spike", "Pit-Bait Ambush", "Crossfire Pinch", "Split-Zone Trap"]
        prev_sig = str(self.game_state.last_plan_signatures.get(self.level_number, ""))
        prev_strat_idx = -1
        if prev_sig:
            prev_strat_idx = int(prev_sig.split("|")[0])
        strat_choices = [i for i in range(len(strategies)) if i != prev_strat_idx]
        chosen_strat = self.rng.choice(strat_choices)
        self._tactic_profile = chosen_strat % 3
        self._strategy_name = strategies[chosen_strat]

        if "|" in prev_sig:
            self._decode_prev_cols(prev_sig)

        spawn_pos = self.player.spawn_position
        candidates = self._scan_arena_candidates(spawn_pos)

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

        plan_spikes: list[dict[str, Any]] = [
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

        rejected_count = 0
        hole_picks: list[dict[str, Any]] = []
        wall_picks: list[dict[str, Any]] = []
        spike_picks: list[dict[str, Any]] = []
        hole_focus = Vec2(0.0, 0.0)
        wall_focus = Vec2(0.0, 0.0)

        # Round 1: HoleAgent
        hole_target_count = min(2, len(self._get_all_dyn_floors()))
        hole_cands = [dict(c) for c in candidates["holes"]]
        self.rng.shuffle(hole_cands)
        self._sort_hole_candidates(hole_cands, hole_picks)
        hole_attempts = 0
        for h_cand in hole_cands:
            if len(hole_picks) >= hole_target_count or hole_attempts >= 20:
                break
            if self._overlaps_any_hole(h_cand, plan_holes):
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

        # Round 2: WallAgent
        wall_target_count = min(2, len(self._get_all_dyn_walls()))
        wall_cands = [dict(c) for c in candidates["walls"]]
        self.rng.shuffle(wall_cands)
        self._sort_wall_candidates(wall_cands, hole_focus, wall_picks, chosen_strat)
        wall_attempts = 0
        for w_cand in wall_cands:
            if len(wall_picks) >= wall_target_count or wall_attempts >= 22:
                break
            if self._wall_overlaps_holes_or_walls(w_cand, plan_holes, plan_walls):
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

        # Round 3: SpikeAgent
        spike_target_count = min(3, len(self._get_all_dyn_spikes()))
        spike_cands = [dict(c) for c in candidates["spikes"]]
        self.rng.shuffle(spike_cands)
        for s_idx in range(spike_target_count):
            self._sort_spike_candidates(spike_cands, hole_focus, wall_focus, spike_picks, chosen_strat, s_idx)
            spike_attempts = 0
            for s_cand in spike_cands:
                if spike_attempts >= 18:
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
        self._attempt_spike_pressures = 0
        self._attempt_wall_pressures = 0
        self._spike_pressured_ids.clear()
        self._wall_pressured_ids.clear()
        self._coord_vetoed += rejected_count
        self._coord_approved += len(hole_picks) + len(wall_picks) + len(spike_picks)

        # 1. Floors & carved solid tiles
        dyn_floors = self._get_all_dyn_floors()
        self._prev_hole_cols.clear()
        for i, fl in enumerate(dyn_floors):
            if i < len(hole_picks):
                h = hole_picks[i]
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
                    95.0,
                    0.27,
                    step_trig,
                    depth,
                )
                self._prev_hole_cols.append(int(h["col"]))
            else:
                fl.visible = False
                fl.configure_and_reset(Vec2(-400.0, -400.0), 1, "unused", "decoy", 0.0, 0.3, False, 1)

        # 2. Walls (modulated by GA genome)
        dyn_walls = self._get_all_dyn_walls()
        self._prev_wall_cols.clear()
        ga_range_mult = float(self._active_wall_genome.get("range_mult", 1.0))
        ga_tel_scale = float(self._active_wall_genome.get("telegraph_scale", 1.0))
        for i, wl in enumerate(dyn_walls):
            if i < len(wall_picks):
                w = wall_picks[i]
                wl.visible = True
                wl.configure_and_reset(
                    w["pos"],
                    w["move_offset"],
                    int(w["w_tiles"]),
                    int(w["h_tiles"]),
                    str(w["group_id"]),
                    str(w["role"]),
                    clamp(float(w["trigger_range"]) * ga_range_mult, 105.0, 210.0),
                    clamp(float(w["telegraph"]) * ga_tel_scale, 0.22, 0.34),
                    0.0,
                )
                self._prev_wall_cols.append(int(w["col"]))
            else:
                wl.visible = False
                wl.configure_and_reset(
                    Vec2(-400.0, -400.0), Vec2(0.0, 0.0), 1, 1, "unused", "decoy", 0.0, 0.3, 0.0
                )

        # 3. Spikes (modulated by Thompson Sampling arm)
        dyn_spikes = self._get_all_dyn_spikes()
        self._prev_spike_cols.clear()
        ts_range_mult = float(self._active_spike_arm.get("range_mult", 1.0))
        ts_tel_mult = float(self._active_spike_arm.get("telegraph_mult", 1.0))
        for i, sp in enumerate(dyn_spikes):
            if i < len(spike_picks):
                s = spike_picks[i]
                sp.visible = True
                sp.configure_and_reset(
                    s["pos"],
                    int(s["dir"]),
                    int(s["span"]),
                    str(s["group_id"]),
                    str(s["role"]),
                    clamp(float(s["trigger_range"]) * ts_range_mult, 92.0, 175.0),
                    clamp(float(s.get("telegraph", 0.28)) * ts_tel_mult, 0.22, 0.34),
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
        self._last_verify_ms = float(path_res["elapsed_ms"])
        self.predictor.reset(self.player.position)
        self.bot_player.set_path(self.verified_path_points)
        self.bot_player.reset()

        self.game_state.last_plan_signatures[self.level_number] = "%d|%s|%s|%s" % (
            chosen_strat,
            ",".join(str(c) for c in self._prev_hole_cols),
            ",".join(str(c) for c in self._prev_wall_cols),
            ",".join(str(c) for c in self._prev_spike_cols),
        )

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

    def _place_adaptive_platforms_and_stairs(self) -> None:
        spawn_pos = self.player.spawn_position
        used_spots: list[Vec2] = []
        plat_spots: list[Vec2] = []
        for r in range(8, 13):
            for c in range(6, COLS - 6, 3):
                clear = True
                for dr in range(-2, 2):
                    for dc in range(-2, 3):
                        if (c + dc, r + dr) in self._base_solid_cells:
                            clear = False
                            break
                    if not clear:
                        break
                if clear:
                    p = Vec2(float(c) * TILE_SIZE + 20.0, float(r) * TILE_SIZE + 10.0)
                    if not self._is_in_safe_zone(p, spawn_pos, 180.0, 145.0):
                        plat_spots.append(p)

        self.rng.shuffle(plat_spots)
        for i, pl in enumerate(self.platforms):
            pl.visible = False
            pl.configure_and_reset(Vec2(-400.0, -400.0), 2, Vec2(0.0, 0.0), "unused")
            for cand in plat_spots:
                if any(cand.distance_to(u) < 220.0 for u in used_spots):
                    continue
                range_v = Vec2(56.0, 0.0) if (i % 2 == 0) else Vec2(46.0, 22.0)
                pl.visible = True
                pl.configure_and_reset(cand, 2, range_v, f"platform_{i}")
                test_rects = self._collect_platform_and_stair_rects()
                if LevelSolvabilityChecker.is_level_solvable(
                    self._base_solid_cells,
                    self._active_plan_holes,
                    self._active_plan_walls,
                    self._active_plan_spikes,
                    spawn_pos,
                    self._goal_positions,
                    self.gravity_on_laugh,
                    test_rects,
                ):
                    used_spots.append(cand)
                    break
                pl.visible = False
                pl.configure_and_reset(Vec2(-400.0, -400.0), 2, Vec2(0.0, 0.0), "unused")

        for st in self.stairs:
            st.visible = False
            st.configure_and_reset(Vec2(-400.0, -400.0), "unused")
            for cand in plat_spots:
                if cand.y < 360.0 or cand.y > 540.0:
                    continue
                if any(cand.distance_to(u) < 190.0 for u in used_spots):
                    continue
                st.visible = True
                st.configure_and_reset(cand, "stairs_0")
                test_rects = self._collect_platform_and_stair_rects()
                if LevelSolvabilityChecker.is_level_solvable(
                    self._base_solid_cells,
                    self._active_plan_holes,
                    self._active_plan_walls,
                    self._active_plan_spikes,
                    spawn_pos,
                    self._goal_positions,
                    self.gravity_on_laugh,
                    test_rects,
                ):
                    used_spots.append(cand)
                    break
                st.visible = False
                st.configure_and_reset(Vec2(-400.0, -400.0), "unused")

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
        if any(pos.distance_to(bs.position) < 75.0 for bs in self._button_spikes):
            return True
        return False

    def _sort_hole_candidates(self, cands: list[dict[str, Any]], existing: list[dict[str, Any]]) -> None:
        for c in cands:
            c["_score"] = self._score_hole_candidate(c, existing)
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _sort_wall_candidates(
        self, cands: list[dict[str, Any]], hole_focus: Vec2, existing: list[dict[str, Any]], strat: int
    ) -> None:
        for c in cands:
            c["_score"] = self._score_wall_candidate(c, hole_focus, existing, strat)
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _sort_spike_candidates(
        self,
        cands: list[dict[str, Any]],
        hole_focus: Vec2,
        wall_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        s_idx: int,
    ) -> None:
        for c in cands:
            c["_score"] = self._score_spike_candidate(c, hole_focus, wall_focus, existing, strat, s_idx)
        cands.sort(key=lambda a: float(a["_score"]), reverse=True)

    def _score_hole_candidate(self, h: dict[str, Any], existing: list[dict[str, Any]]) -> float:
        s = self.rng.uniform(0.0, 2.5)
        if h["carve"]:
            s += 2.2
        h_col = int(h["col"])
        h_pos: Vec2 = h["pos"]
        for pc in self._prev_hole_cols:
            if abs(h_col - pc) <= 2:
                s -= 6.0
        if existing:
            ex_pos: Vec2 = existing[0]["pos"]
            if abs(h_pos.x - ex_pos.x) > 260.0:
                s += 2.5
        return s

    def _score_wall_candidate(
        self, w: dict[str, Any], hole_focus: Vec2, existing: list[dict[str, Any]], strat: int
    ) -> float:
        s = self.rng.uniform(0.0, 2.0)
        w_col = int(w["col"])
        w_pos: Vec2 = w["pos"]
        w_move: Vec2 = w["move_offset"]
        for pc in self._prev_wall_cols:
            if abs(w_col - pc) <= 2:
                s -= 6.0
        if hole_focus != Vec2(0.0, 0.0) and not existing:
            dx = w_pos.x - hole_focus.x
            dy = abs(w_pos.y - hole_focus.y)
            if strat in (0, 1, 2) and 60.0 <= dx <= 185.0 and dy < 120.0:
                s += 4.5
            elif strat == 2 and abs(dx) <= 100.0 and w_move.y > 0.0:
                s += 4.0
        if self.gravity_on_laugh and w_move.y > 0.0:
            s += 2.5
        return s

    def _score_spike_candidate(
        self,
        sp: dict[str, Any],
        hole_focus: Vec2,
        wall_focus: Vec2,
        existing: list[dict[str, Any]],
        strat: int,
        s_idx: int,
    ) -> float:
        s = self.rng.uniform(0.0, 2.2)
        sp_col = int(sp["col"])
        sp_pos: Vec2 = sp["pos"]
        sp_dir = int(sp["dir"])
        for pc in self._prev_spike_cols:
            if abs(sp_col - pc) <= 1:
                s -= 5.5
        if s_idx == 0:
            if wall_focus != Vec2(0.0, 0.0):
                dx = sp_pos.x - wall_focus.x
                dy = abs(sp_pos.y - wall_focus.y)
                if strat == 0 and 65.0 <= dx <= 155.0 and dy < 110.0:
                    s += 5.5
                elif abs(dx) <= 130.0 and sp_dir == 1:
                    s += 3.5
            if hole_focus != Vec2(0.0, 0.0):
                hdx = sp_pos.x - hole_focus.x
                if 55.0 <= abs(hdx) <= 130.0:
                    s += 3.2
        if self.gravity_on_laugh and sp_dir == 1 and s_idx == 1:
            s += 5.0
        if existing:
            min_d = min(sp_pos.distance_to(ex["pos"]) for ex in existing)
            if min_d > 220.0:
                s += 1.8
        return s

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

    @staticmethod
    def _wall_overlaps_holes_or_walls(
        w: dict[str, Any], holes_list: list[dict[str, Any]], walls_list: list[dict[str, Any]]
    ) -> bool:
        r_i: RectF = w["rect_idle"]
        r_s: RectF = w["rect_shifted"]
        for other in walls_list:
            if (
                r_i.intersects(other["rect_idle"])
                or r_s.intersects(other["rect_shifted"])
                or r_i.intersects(other["rect_shifted"])
            ):
                return True
        for h in holes_list:
            h_rect = RectF(
                float(h["col"]) * TILE_SIZE - 4.0,
                float(h["row"]) * TILE_SIZE - 84.0,
                float(h["width"]) * TILE_SIZE + 8.0,
                168.0,
            )
            if r_i.intersects(h_rect) or r_s.intersects(h_rect):
                return True
        return False

    @staticmethod
    def _spike_overlaps_invalid(
        sp: dict[str, Any],
        holes_list: list[dict[str, Any]],
        walls_list: list[dict[str, Any]],
        spikes_list: list[dict[str, Any]],
    ) -> bool:
        sr: RectF = sp["rect"]
        if any(sr.grow(10.0).intersects(other["rect"]) for other in spikes_list):
            return True
        if any(
            sr.grow(4.0).intersects(w["rect_idle"]) or sr.grow(4.0).intersects(w["rect_shifted"])
            for w in walls_list
        ):
            return True
        for h in holes_list:
            h_rect = RectF(
                float(h["col"]) * TILE_SIZE,
                float(h["row"]) * TILE_SIZE - 16.0,
                float(h["width"]) * TILE_SIZE,
                36.0,
            )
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
        solids: list[tuple[RectF, Any]] = []
        for c, r in self._live_solid_cells:
            solids.append((RectF(float(c) * TILE_SIZE, float(r) * TILE_SIZE, TILE_SIZE, TILE_SIZE), None))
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

    def step(
        self,
        delta: float,
        move_input: float = 0.0,
        jump_just_pressed: bool = False,
        jump_just_released: bool = False,
        dash_just_pressed: bool = False,
    ) -> None:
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

        if self._grav_flash_alpha > 0.0:
            self._grav_flash_alpha = max(0.0, self._grav_flash_alpha - delta * 1.9)

        if self._shake_strength > 0.1 and self.game_state.screen_shake_enabled:
            self._shake_strength = lerpf(self._shake_strength, 0.0, 14.0 * delta)
            self.camera_offset = Vec2(
                self.rng.uniform(-self._shake_strength, self._shake_strength),
                self.rng.uniform(-self._shake_strength, self._shake_strength),
            )
        else:
            self._shake_strength = 0.0
            self.camera_offset = Vec2(0.0, 0.0)

        self._coord_cooldown = max(0.0, self._coord_cooldown - delta)
        self._laugh_cooldown = max(0.0, self._laugh_cooldown - delta)
        self._gravity_cooldown = max(0.0, self._gravity_cooldown - delta)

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
            for pl in self.platforms:
                if pl.visible:
                    decision = AdaptiveAIBrain.evaluate_platform_fuzzy(
                        pl.position, pl.home_position, pl.patrol_range, self.predictor, self.player.position
                    )
                    pl.apply_fuzzy_decision(decision, delta)
        else:
            for pl in self.platforms:
                if pl.visible and self._rewind_lock > 0.0:
                    pl.apply_fuzzy_decision({"mode": "PATROL"}, delta)

        # Bot controls
        if self.game_state.bot_player_enabled and not self.player.is_dead and not self.player.is_locked:
            self.player.bot_controlled = True
            cmd = self.bot_player.compute_controls(
                self.player,
                delta,
                self._live_solid_cells,
                self.spikes,
                self.floors,
                self.walls,
                self._goal_positions,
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

        solids = self._collect_solid_rects()
        self.player.physics_step(
            delta,
            move_input,
            jump_just_pressed,
            jump_just_released,
            dash_just_pressed,
            solids,
        )

        p_aabb = self.player.aabb
        for fl in self.floors:
            fl.update(delta, None if self.player.is_dead or self.player.is_locked else p_aabb)

        if self.player.is_dead or self.player.is_locked:
            return

        # Out-of-bounds pit/ceiling death
        if self.player.position.y > 760.0 or self.player.position.y < -65.0:
            self.player.die("pit")
            return

        # Spike collision check
        for sp in self.spikes:
            if sp.is_lethal and p_aabb.intersects(sp.hurt_rect):
                self.player.die("spike")
                return

        # Golden Gear pickup
        for gear in self.golden_gears:
            gear.check_pickup(p_aabb, self.player.is_dead, self.player.is_locked)

        # Exit Portal check
        for portal in self.exit_portals:
            if portal.check_enter(p_aabb, self.player.is_dead):
                return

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

        for ag in self.agents:
            ag.face_target(self.player.position.x)

        for npc in self.helper_npcs:
            npc.evaluate_player(self.player.position)

        self._evaluate_coordinated_traps()

    def _evaluate_coordinated_traps(self) -> None:
        p_pos = self.player.position

        # 1. Spikes (Thompson Sampling)
        ts_lead = float(self._active_spike_arm.get("lead_time", 0.16))
        ts_air_bias = float(self._active_spike_arm.get("air_bias", 0.0))
        spike_pred = self.predictor.predicted_pos_at(ts_lead)
        for sp in self.spikes:
            if not sp.visible or sp.always_extended or sp.role == "button":
                continue
            if sp.state == "EXTENDED":
                if id(sp) not in self._spike_pressured_ids and p_pos.distance_to(sp.position) < 62.0:
                    self._spike_pressured_ids.add(id(sp))
                    self._attempt_spike_pressures += 1
                continue
            if sp.state != "RETRACTED" or sp.role == "followup":
                continue
            dx = abs(spike_pred.x - sp.position.x)
            dy = abs(spike_pred.y - sp.position.y)
            trigger_dist = sp.trigger_range
            if ts_air_bias > 0.5 and self.predictor.is_airborne:
                trigger_dist *= 1.15
            if self._tactic_profile == 1 and sp.role == "decoy":
                trigger_dist *= 0.72
            if dx <= trigger_dist and dy <= 118.0:
                sp.trigger()
                self._notify_agent_taunt(AgentType.SPIKE, "trap", sp.position)
                self._trigger_followup_group(sp.group_id, sp)
                break

        # 2. Walls (GA)
        ga_lead = float(self._active_wall_genome.get("lead_time", 0.16))
        wall_pred = self.predictor.predicted_pos_at(ga_lead)
        for wl in self.walls:
            if not wl.visible or wl.role == "button":
                continue
            if wl.state in ("SHIFTED", "MOVING"):
                if id(wl) not in self._wall_pressured_ids and p_pos.distance_to(wl.position) < 78.0:
                    self._wall_pressured_ids.add(id(wl))
                    self._attempt_wall_pressures += 1
                continue
            if wl.role == "followup" or wl.state != "IDLE":
                continue
            dist = wall_pred.distance_to(wl.position)
            if dist <= wl.trigger_range:
                if self._tactic_profile == 2 and dist > wl.trigger_range * 0.78:
                    continue
                wl.trigger()
                self._notify_agent_taunt(AgentType.WALL, "trap", wl.position)
                self._trigger_followup_group(wl.group_id, wl)
                break

        # 3. Holes (Kalman)
        hole_pred = self.predictor.predicted_pos_at(0.16)
        for fl in self.floors:
            if not fl.visible or fl.role in ("button", "followup") or fl.state != "SOLID":
                continue
            dx = abs(hole_pred.x - fl.position.x)
            dy = abs(p_pos.y - fl.position.y)
            if dx <= fl.trigger_range and dy <= 90.0:
                if self._tactic_profile == 0 or not fl.trigger_on_step:
                    fl.trigger()
                    self._notify_agent_taunt(AgentType.HOLE, "trap", fl.position)
                    self._trigger_followup_group(fl.group_id, fl)
                    break

        # 4. Stair Manipulators (MCTS + Fairness Gate)
        for st in self.stairs:
            if not st.visible or not st.can_reconfigure():
                continue
            if p_pos.distance_to(st.position) <= st.trigger_range:
                mcts_res = AdaptiveAIBrain.mcts_select_stair_config(
                    st.position, st.active_config_id, self.predictor, 20, self.rng
                )
                cand_cfg = mcts_res["config"]
                test_rects = self._collect_platform_and_stair_rects(st, cand_cfg)
                verify = LevelSolvabilityChecker.find_solvable_path(
                    self._base_solid_cells,
                    self._active_plan_holes,
                    self._active_plan_walls,
                    self._active_plan_spikes,
                    self.player.spawn_position,
                    self._goal_positions,
                    self.gravity_on_laugh,
                    test_rects,
                )
                self._last_verify_ms = float(verify["elapsed_ms"])
                if verify["solvable"]:
                    self._coord_approved += 1
                    self._path_verified = True
                    self.verified_path_points = list(verify["path_points"])
                    if self.game_state.bot_player_enabled:
                        self.bot_player.set_path(self.verified_path_points)
                    st.request_config(mcts_res)
                    self._notify_agent_taunt(AgentType.WALL, "surprise", st.position)
                else:
                    self._coord_vetoed += 1

    def _trigger_followup_group(self, group_id: str, source: Any) -> None:
        if not group_id or group_id == "default" or self._coord_cooldown > 0.0:
            return
        self._coord_cooldown = 0.55

        def _fire() -> None:
            if self.player.is_dead:
                return
            any_followup = False
            for sp in self.spikes:
                if sp.visible and sp is not source and sp.group_id == group_id and sp.role == "followup":
                    sp.trigger()
                    self._notify_agent_taunt(AgentType.SPIKE, "combo", sp.position)
                    any_followup = True
            for wl in self.walls:
                if wl.visible and wl is not source and wl.group_id == group_id and wl.role == "followup":
                    wl.trigger()
                    self._notify_agent_taunt(AgentType.WALL, "combo", wl.position)
                    any_followup = True
            for fl in self.floors:
                if fl.visible and fl is not source and fl.group_id == group_id and fl.role == "followup":
                    fl.trigger()
                    self._notify_agent_taunt(AgentType.HOLE, "combo", fl.position)
                    any_followup = True
            if self.gravity_on_laugh or any_followup:
                self._maybe_laugh_and_flip(False)

        self._schedule(0.30, _fire)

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

    def _on_portal_cleared(self, _portal: ExitPortal) -> None:
        self.player.is_locked = True
        self.player.velocity = Vec2(0.0, 0.0)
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
        self._grav_flash_alpha = 0.26
        self.audio.play_sfx("telegraph", 0.0)

        def _flip() -> None:
            if self.player.is_dead:
                return
            new_dir = -self.player.gravity_dir
            self.player.set_gravity_dir(new_dir)
            self.audio.play_sfx("gravity", 0.04)
            if self.game_state.screen_shake_enabled:
                self._shake_strength = 6.0
            self.game_state.post_agent_feed(
                "Gravity Flip!",
                "Upside-down!" if new_dir < 0 else "Right-side up!",
                (214, 107, 245),
            )

        def _hide() -> None:
            self._grav_banner_visible = False

        self._schedule(0.32, _flip)
        self._schedule(1.27, _hide)

    def _on_player_died(self, reason: str) -> None:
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

        if self.game_state.screen_shake_enabled:
            self._shake_strength = 11.0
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

            responsible.laugh_on_kill(True)
            buddy = self._find_nearest_agent(self.player.position, responsible)
            if buddy is not None and buddy.position.distance_to(self.player.position) < 235.0:
                buddy.taunt_trap("surprise", True, 1.55)

        def _do_respawn() -> None:
            self.player.respawn()
            self.game_state.attempt_count += 1
            self.plan_collective_ambush(True)

        self._schedule(0.55, self.trigger_rewind_confusion)
        self._schedule(1.10, _do_respawn)

    def trigger_rewind_confusion(self) -> None:
        self._rewind_lock = 1.55
        self._grav_banner_visible = False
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
            "bot_status": self.bot_player.status_text,
        }

    # ------------------------------------------------------------------
    # RENDERING
    # ------------------------------------------------------------------
    def render(self, surface: pygame.Surface) -> None:
        ox = int(round(-self.camera_offset.x))
        oy = int(round(-self.camera_offset.y))
        target = surface
        if ox != 0 or oy != 0:
            target = pygame.Surface((VIEWPORT_W, VIEWPORT_H))

        # Background
        bg = self.assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        target.blit(bg, (0, 0))

        # Base solid tiles
        tile_surf = self.assets.get_scaled("sprites/tile_block.png", 40, 40)
        for c, r in self._live_solid_cells:
            target.blit(tile_surf, (c * 40, r * 40))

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
            gear.render(target, self.assets)
        for npc in self.helper_npcs:
            npc.render(target, self.assets)

        self.player.render(target, self.assets)

        for ag in self.agents:
            ag.render(target, self.assets)
        for ag in self.agents:
            ag.render_bubble(target, self.assets)

        if target is not surface:
            surface.fill((20, 25, 36))
            surface.blit(target, (ox, oy))

        # Gravity flash + banner
        if self._grav_flash_alpha > 0.01:
            flash = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
            flash.fill((173, 64, 235, int(clamp(self._grav_flash_alpha, 0.0, 1.0) * 255)))
            surface.blit(flash, (0, 0))

        if self._grav_banner_visible and self._grav_banner_text:
            font = self.assets.get_font("display", 28)
            outline = font.render(self._grav_banner_text, True, (36, 20, 56))
            main_txt = font.render(self._grav_banner_text, True, (255, 235, 89))
            cx, cy = VIEWPORT_W // 2, 110
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, 2)):
                surface.blit(outline, outline.get_rect(center=(cx + dx, cy + dy)))
            surface.blit(main_txt, main_txt.get_rect(center=(cx, cy)))
