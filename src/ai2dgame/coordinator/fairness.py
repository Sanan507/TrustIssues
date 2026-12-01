"""Coordination and Fairness Layer: arbitration, telegraph checks, and solvability verification."""

from __future__ import annotations

from dataclasses import dataclass

from ai2dgame.config import (
    MAX_SIMULTANEOUS_ACTIONS_PER_TICK,
    MIN_TELEGRAPH_SECONDS,
    SAFE_SPAWN_MARGIN_PX,
)
from ai2dgame.engine.models import (
    ActionProposal,
    FloorPhase,
    HazardPhase,
    Rect,
    WorldEvent,
    WorldState,
)


@dataclass(slots=True)
class VerificationResult:
    """Outcome of checking a candidate world mutation against the Fairness Contract."""

    accepted: bool
    reason: str


class FairnessCoordinator:
    """Arbitrates agent proposals and enforces solvability and fairness constraints."""

    def __init__(self, max_actions_per_tick: int = MAX_SIMULTANEOUS_ACTIONS_PER_TICK) -> None:
        self.max_actions_per_tick = max_actions_per_tick
        self.last_rejected_reasons: list[str] = []

    def verify_feasible_path(self, world: WorldState) -> bool:
        """Verify a physics-feasible path exists to the goal (Phase 2: RRT + A* planner)."""
        goal_rect = world.goal.rect
        for solid in world.static_solids:
            if solid.intersects(goal_rect):
                return False
        for wall in world.walls:
            target = Rect(
                wall.base_rect.x + wall.target_offset_x,
                wall.base_rect.y + wall.target_offset_y,
                wall.rect.width,
                wall.rect.height,
            )
            if target.intersects(goal_rect) or wall.rect.intersects(goal_rect):
                return False
        return True

    def _check_proposal_safety(self, world: WorldState, proposal: ActionProposal) -> VerificationResult:
        player_rect = world.player.rect

        if (
            proposal.action_type
            in {
                "trigger_spike",
                "shift_wall",
                "collapse_floor",
                "toggle_stair",
                "bait_door",
            }
            and proposal.telegraph_seconds < MIN_TELEGRAPH_SECONDS
        ):
            return VerificationResult(False, "insufficient_telegraph_window")

        if proposal.action_type == "trigger_spike":
            spike = next((s for s in world.spikes if s.entity_id == proposal.target_id), None)
            if spike is None:
                return VerificationResult(False, "unknown_spike")
            if spike.rect.intersects(player_rect, margin=SAFE_SPAWN_MARGIN_PX):
                return VerificationResult(False, "spike_too_close_to_player")

        elif proposal.action_type == "shift_wall":
            wall = next((w for w in world.walls if w.entity_id == proposal.target_id), None)
            if wall is None:
                return VerificationResult(False, "unknown_wall")
            off_x = max(wall.min_offset_x, min(wall.max_offset_x, float(proposal.payload.get("offset_x", 0.0))))
            off_y = max(wall.min_offset_y, min(wall.max_offset_y, float(proposal.payload.get("offset_y", 0.0))))
            candidate_rect = Rect(
                wall.base_rect.x + off_x,
                wall.base_rect.y + off_y,
                wall.base_rect.width,
                wall.base_rect.height,
            )
            if candidate_rect.intersects(player_rect, margin=SAFE_SPAWN_MARGIN_PX):
                return VerificationResult(False, "wall_overlaps_player")

        elif proposal.action_type == "collapse_floor":
            floor = next((f for f in world.floors if f.entity_id == proposal.target_id), None)
            if floor is None or (not floor.collapsible and floor.slide_dx == 0.0):
                return VerificationResult(False, "invalid_floor")

        elif proposal.action_type == "bait_door":
            idx = int(proposal.payload.get("anchor_idx", 0))
            if idx < 0 or idx >= len(world.goal.alt_anchors):
                return VerificationResult(False, "invalid_door_anchor")

        return VerificationResult(True, "ok")

    def _apply_proposal(self, world: WorldState, proposal: ActionProposal) -> bool:
        if proposal.action_type == "trigger_spike":
            spike = next((s for s in world.spikes if s.entity_id == proposal.target_id), None)
            if spike and spike.phase == HazardPhase.IDLE:
                spike.phase = HazardPhase.WARNING
                spike.telegraph_remaining = proposal.telegraph_seconds
                world.events.append(WorldEvent("telegraph", spike.rect.center_x, spike.rect.center_y, "spike"))
                return True

        elif proposal.action_type == "collapse_floor":
            floor = next((f for f in world.floors if f.entity_id == proposal.target_id), None)
            if floor and floor.phase == FloorPhase.SOLID:
                candidate = world.clone_for_planning()
                cand_floor = next(f for f in candidate.floors if f.entity_id == proposal.target_id)
                cand_floor.phase = FloorPhase.OPEN
                if not self.verify_feasible_path(candidate):
                    return False
                floor.phase = FloorPhase.WARNING
                floor.telegraph_remaining = proposal.telegraph_seconds
                world.events.append(WorldEvent("telegraph", floor.rect.center_x, floor.rect.center_y, "floor"))
                return True

        elif proposal.action_type == "shift_wall":
            wall = next((w for w in world.walls if w.entity_id == proposal.target_id), None)
            if wall and wall.phase == HazardPhase.IDLE:
                off_x = max(
                    wall.min_offset_x,
                    min(wall.max_offset_x, float(proposal.payload.get("offset_x", 0.0))),
                )
                off_y = max(
                    wall.min_offset_y,
                    min(wall.max_offset_y, float(proposal.payload.get("offset_y", 0.0))),
                )
                candidate = world.clone_for_planning()
                cand_wall = next(w for w in candidate.walls if w.entity_id == proposal.target_id)
                cand_wall.target_offset_x = off_x
                cand_wall.target_offset_y = off_y
                if not self.verify_feasible_path(candidate):
                    return False
                wall.target_offset_x = off_x
                wall.target_offset_y = off_y
                wall.phase = HazardPhase.WARNING
                wall.telegraph_remaining = proposal.telegraph_seconds
                world.events.append(WorldEvent("telegraph", wall.rect.center_x, wall.rect.center_y, "wall"))
                return True

        elif proposal.action_type == "adjust_platform_vx":
            plat = next((p for p in world.platforms if p.entity_id == proposal.target_id), None)
            if plat:
                plat.vx = max(-145.0, min(145.0, float(proposal.payload.get("vx", plat.vx))))
                return True

        elif proposal.action_type == "adjust_saw_speed":
            saw = next((s for s in world.saws if s.entity_id == proposal.target_id), None)
            if saw:
                saw.speed = max(60.0, min(220.0, float(proposal.payload.get("speed", saw.speed))))
                return True

        elif proposal.action_type == "toggle_stair":
            stair = next((s for s in world.stairs if s.entity_id == proposal.target_id), None)
            if stair and stair.pending_extended is None:
                target_ext = bool(proposal.payload.get("extended", not stair.extended))
                if target_ext == stair.extended:
                    return False
                candidate = world.clone_for_planning()
                cand_stair = next(s for s in candidate.stairs if s.entity_id == proposal.target_id)
                cand_stair.extended = target_ext
                if not self.verify_feasible_path(candidate):
                    return False
                stair.pending_extended = target_ext
                stair.telegraph_remaining = proposal.telegraph_seconds
                world.events.append(WorldEvent("telegraph", stair.rect.center_x, stair.rect.center_y, "stair"))
                return True

        elif proposal.action_type == "bait_door":
            idx = int(proposal.payload.get("anchor_idx", 0))
            door = world.goal
            if not door.relocated and door.pending_anchor_idx is None and 0 <= idx < len(door.alt_anchors):
                ax, ay = door.alt_anchors[idx]
                candidate = world.clone_for_planning()
                candidate.goal.rect.x, candidate.goal.rect.y = ax, ay
                if not self.verify_feasible_path(candidate):
                    return False
                door.pending_anchor_idx = idx
                door.telegraph_remaining = proposal.telegraph_seconds
                world.events.append(WorldEvent("telegraph", door.rect.center_x, door.rect.center_y, "door"))
                return True

        return False

    def arbitrate_and_apply(
        self,
        world: WorldState,
        proposals: list[ActionProposal],
    ) -> list[ActionProposal]:
        """Rank proposals, filter via Fairness Contract, and commit approved mutations."""
        self.last_rejected_reasons.clear()
        ranked = sorted(proposals, key=lambda p: p.disruption_score, reverse=True)
        applied: list[ActionProposal] = []
        seen_targets: set[str] = set()

        for proposal in ranked:
            if len(applied) >= self.max_actions_per_tick:
                self.last_rejected_reasons.append(f"{proposal.target_id}: action_budget_exceeded")
                continue
            if proposal.target_id in seen_targets:
                self.last_rejected_reasons.append(f"{proposal.target_id}: target_conflict")
                continue

            safety = self._check_proposal_safety(world, proposal)
            if not safety.accepted:
                self.last_rejected_reasons.append(f"{proposal.target_id}: {safety.reason}")
                continue

            if self._apply_proposal(world, proposal):
                applied.append(proposal)
                seen_targets.add(proposal.target_id)
            else:
                self.last_rejected_reasons.append(f"{proposal.target_id}: reachability_or_state_rejected")

        return applied
