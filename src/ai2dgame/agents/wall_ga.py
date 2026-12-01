"""Manipulator wall and collapsible floor agent driven by Genetic Algorithm policies."""

from __future__ import annotations

from dataclasses import dataclass, field

from ai2dgame.agents.base import AdaptiveAgent
from ai2dgame.config import MIN_TELEGRAPH_SECONDS
from ai2dgame.engine.models import ActionProposal, FloorPhase, HazardPhase, WorldState


@dataclass(slots=True)
class WallGene:
    """Single evolved trigger-response rule for a manipulator wall."""

    wall_id: str
    trigger_distance_x: float = 95.0
    offset_x: float = 0.0
    offset_y: float = -48.0


@dataclass
class GeneticWallAgent(AdaptiveAgent):
    """Proposes wall shifts and collapsible floor drops from evolved/affordance policies."""

    name: str = "wall_ga"
    genome: list[WallGene] = field(default_factory=list)

    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        proposals: list[ActionProposal] = []
        gene_map = {g.wall_id: g for g in self.genome}
        px = world.player.rect.center_x
        py = world.player.rect.center_y

        for wall in world.walls:
            if not wall.ai_controllable or wall.phase != HazardPhase.IDLE:
                continue
            gene = gene_map.get(wall.entity_id)
            trigger_dx = gene.trigger_distance_x if gene else 110.0
            dx = abs(px - wall.rect.center_x)
            dy = abs(py - wall.rect.center_y)
            if dx <= trigger_dx and dy <= 140.0 and wall.rect.x == wall.base_rect.x and wall.rect.y == wall.base_rect.y:
                if gene is not None:
                    offset_x = gene.offset_x
                    offset_y = gene.offset_y
                else:
                    offset_y = (
                        wall.max_offset_y
                        if abs(wall.max_offset_y) >= abs(wall.min_offset_y)
                        else wall.min_offset_y
                    )
                    offset_x = 0.0
                    if offset_y == 0.0:
                        offset_x = (
                            wall.max_offset_x
                            if abs(wall.max_offset_x) >= abs(wall.min_offset_x)
                            else wall.min_offset_x
                        )
                proposals.append(
                    ActionProposal(
                        agent_name=self.name,
                        target_id=wall.entity_id,
                        action_type="shift_wall",
                        payload={"offset_x": offset_x, "offset_y": offset_y},
                        disruption_score=0.78,
                        telegraph_seconds=MIN_TELEGRAPH_SECONDS,
                    )
                )

        for floor in world.floors:
            if (
                not floor.ai_controllable
                or (not floor.collapsible and floor.slide_dx == 0.0)
                or floor.phase != FloorPhase.SOLID
            ):
                continue
            on_or_approaching = (
                abs(px - floor.rect.center_x) <= floor.rect.width * 0.55
                and abs(world.player.rect.bottom - floor.rect.y) <= 28.0
            )
            if on_or_approaching:
                proposals.append(
                    ActionProposal(
                        agent_name=self.name,
                        target_id=floor.entity_id,
                        action_type="collapse_floor",
                        payload={},
                        disruption_score=0.82,
                        telegraph_seconds=MIN_TELEGRAPH_SECONDS,
                    )
                )
        return proposals
