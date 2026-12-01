"""Data models for the Level Devil object-affordance world, player feel, and agent proposals."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


@dataclass(slots=True)
class Rect:
    """Axis-aligned bounding box in world pixel coordinates."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def center_x(self) -> float:
        return self.x + self.width * 0.5

    @property
    def center_y(self) -> float:
        return self.y + self.height * 0.5

    def intersects(self, other: Rect, margin: float = 0.0) -> bool:
        """Return True if this rect overlaps another rect expanded symmetrically by margin."""
        return (
            self.x < other.right + margin
            and self.right + margin > other.x
            and self.y < other.bottom + margin
            and self.bottom + margin > other.y
        )

    def circle_intersects(self, cx: float, cy: float, radius: float) -> bool:
        """Return True if a circle (e.g., sawblade) intersects this rectangle."""
        closest_x = max(self.x, min(cx, self.right))
        closest_y = max(self.y, min(cy, self.bottom))
        dx = cx - closest_x
        dy = cy - closest_y
        return dx * dx + dy * dy <= radius * radius

    def copy(self) -> Rect:
        return Rect(self.x, self.y, self.width, self.height)


class HazardPhase(StrEnum):
    """Lifecycle phase for telegraph-enforced traps."""

    IDLE = "idle"
    WARNING = "warning"
    ACTIVE = "active"
    COOLDOWN = "cooldown"


class FloorPhase(StrEnum):
    """Lifecycle phase for collapsible/splitting floor segments."""

    SOLID = "solid"
    WARNING = "warning"
    OPEN = "open"
    RECOVERING = "recovering"


@dataclass(slots=True)
class PlayerInput:
    """Discrete frame input for human or bot controllers."""

    move_dir: int = 0  # -1 left, 0 idle, 1 right
    jump_pressed: bool = False  # edge-triggered or held press
    jump_held: bool = False  # True while jump key remains held


@dataclass(slots=True)
class PlayerState:
    """Mutable kinematic, feel, and animation state of the player."""

    rect: Rect
    vx: float = 0.0
    vy: float = 0.0
    on_ground: bool = False
    was_on_ground: bool = False
    coyote_timer: float = 0.0
    jump_buffer_timer: float = 0.0
    facing: int = 1
    run_cycle: float = 0.0
    squash_x: float = 1.0
    squash_y: float = 1.0
    alive: bool = True
    death_reason: str = ""
    respawn_timer: float = 0.0
    reached_goal: bool = False


@dataclass(slots=True)
class FloorSegmentState:
    """Collapsible or sliding floor segment controllable by AI."""

    entity_id: str
    rect: Rect
    base_rect: Rect
    collapsible: bool = True
    slide_dx: float = 0.0
    recover_seconds: float = 2.0
    ai_controllable: bool = True
    phase: FloorPhase = FloorPhase.SOLID
    telegraph_remaining: float = 0.0
    open_remaining: float = 0.0


@dataclass(slots=True)
class WallState:
    """Adaptive slamming/shifting wall with smooth interpolation and crush detection."""

    entity_id: str
    rect: Rect
    base_rect: Rect
    min_offset_x: float = -120.0
    max_offset_x: float = 120.0
    min_offset_y: float = -120.0
    max_offset_y: float = 120.0
    target_offset_x: float = 0.0
    target_offset_y: float = 0.0
    move_speed: float = 380.0
    ai_controllable: bool = True
    phase: HazardPhase = HazardPhase.IDLE
    telegraph_remaining: float = 0.0


@dataclass(slots=True)
class SpikeState:
    """Directional spike cluster with telegraphing lifecycle."""

    entity_id: str
    rect: Rect
    direction: Literal["up", "down", "left", "right"] = "up"
    ai_controllable: bool = True
    phase: HazardPhase = HazardPhase.IDLE
    telegraph_remaining: float = 0.0
    active_remaining: float = 0.0
    cooldown_remaining: float = 0.0


@dataclass(slots=True)
class MovingPlatformState:
    """Adaptive moving platform that carries the player smoothly."""

    entity_id: str
    rect: Rect
    base_rect: Rect
    min_x: float
    max_x: float
    vx: float = 95.0
    ai_controllable: bool = True


@dataclass(slots=True)
class StairState:
    """Reconfigurable stair step controlled by MCTS."""

    entity_id: str
    rect: Rect
    extended: bool = True
    ai_controllable: bool = True
    pending_extended: bool | None = None
    telegraph_remaining: float = 0.0


@dataclass(slots=True)
class SawbladeState:
    """Patrolling circular saw hazard along a line segment."""

    entity_id: str
    x: float
    y: float
    start_x: float
    start_y: float
    end_x: float
    end_y: float
    radius: float = 16.0
    speed: float = 140.0
    progress: float = 0.0
    direction: int = 1
    angle_deg: float = 0.0
    ai_controllable: bool = True


@dataclass(slots=True)
class CheckpointState:
    """Checkpoint flag updating active respawn location."""

    entity_id: str
    rect: Rect
    activated: bool = False


@dataclass(slots=True)
class FakeBlockState:
    """Troll block that is either invisible-until-hit or solid-looking-but-passable."""

    entity_id: str
    rect: Rect
    kind: Literal["hidden", "passable"] = "passable"
    revealed: bool = False


@dataclass(slots=True)
class CameraState:
    """2D viewport camera clamped to world boundaries."""

    x: float = 0.0
    y: float = 0.0
    viewport_w: int = 1080
    viewport_h: int = 600

    def snap(self, target_x: float, target_y: float, world_w: int, world_h: int) -> None:
        max_x = max(0.0, float(world_w - self.viewport_w))
        max_y = max(0.0, float(world_h - self.viewport_h))
        self.x = max(0.0, min(target_x - self.viewport_w * 0.5, max_x))
        self.y = max(0.0, min(target_y - self.viewport_h * 0.5, max_y))

    def follow(
        self,
        target_x: float,
        target_y: float,
        world_w: int,
        world_h: int,
        dt: float,
        smoothing: float = 10.0,
    ) -> None:
        max_x = max(0.0, float(world_w - self.viewport_w))
        max_y = max(0.0, float(world_h - self.viewport_h))
        desired_x = max(0.0, min(target_x - self.viewport_w * 0.5, max_x))
        desired_y = max(0.0, min(target_y - self.viewport_h * 0.5, max_y))
        alpha = min(1.0, smoothing * dt)
        self.x += (desired_x - self.x) * alpha
        self.y += (desired_y - self.y) * alpha


@dataclass(slots=True)
class GoalDoorState:
    """Exit door supporting AI-driven bait relocation between verified anchors."""

    rect: Rect
    base_rect: Rect
    alt_anchors: list[tuple[float, float]] = field(default_factory=list)
    active_anchor_idx: int = -1
    relocated: bool = False
    telegraph_remaining: float = 0.0
    pending_anchor_idx: int | None = None


@dataclass(slots=True)
class WorldEvent:
    """Ephemeral visual/audio event emitted during a simulation tick."""

    kind: str  # "jump", "land", "death", "goal", "telegraph", "slam", "door_bait", "checkpoint"
    x: float
    y: float
    detail: str = ""


@dataclass(slots=True)
class ActionProposal:
    """Candidate environmental mutation submitted by an adaptive agent."""

    agent_name: str
    target_id: str
    action_type: str
    payload: dict[str, Any] = field(default_factory=dict)
    disruption_score: float = 0.0
    telegraph_seconds: float = 0.25


@dataclass(slots=True)
class WorldState:
    """Complete deterministic snapshot of a level run."""

    level_name: str
    subtitle: str
    width: int
    height: int
    spawn: tuple[float, float]
    active_spawn: tuple[float, float]
    goal: GoalDoorState
    player: PlayerState
    static_solids: list[Rect] = field(default_factory=list)
    floors: list[FloorSegmentState] = field(default_factory=list)
    walls: list[WallState] = field(default_factory=list)
    spikes: list[SpikeState] = field(default_factory=list)
    platforms: list[MovingPlatformState] = field(default_factory=list)
    stairs: list[StairState] = field(default_factory=list)
    saws: list[SawbladeState] = field(default_factory=list)
    checkpoints: list[CheckpointState] = field(default_factory=list)
    fake_blocks: list[FakeBlockState] = field(default_factory=list)
    camera: CameraState = field(default_factory=CameraState)
    theme: str = "amber_crypt"
    taunts: list[str] = field(default_factory=list)
    events: list[WorldEvent] = field(default_factory=list)
    elapsed_time: float = 0.0
    attempts: int = 1
    deaths: int = 0
    last_taunt: str = ""

    def clone_for_planning(self) -> WorldState:
        """Create a fast, isolated copy for reachability checks and MCTS rollouts.

        Immutable static geometry and taunt strings are shared by reference while
        all mutable entity and player states are cloned.
        """
        p = self.player
        cloned_player = PlayerState(
            rect=p.rect.copy(),
            vx=p.vx,
            vy=p.vy,
            on_ground=p.on_ground,
            was_on_ground=p.was_on_ground,
            coyote_timer=p.coyote_timer,
            jump_buffer_timer=p.jump_buffer_timer,
            facing=p.facing,
            run_cycle=p.run_cycle,
            squash_x=p.squash_x,
            squash_y=p.squash_y,
            alive=p.alive,
            death_reason=p.death_reason,
            respawn_timer=p.respawn_timer,
            reached_goal=p.reached_goal,
        )
        cloned_goal = GoalDoorState(
            rect=self.goal.rect.copy(),
            base_rect=self.goal.base_rect.copy(),
            alt_anchors=list(self.goal.alt_anchors),
            active_anchor_idx=self.goal.active_anchor_idx,
            relocated=self.goal.relocated,
            telegraph_remaining=self.goal.telegraph_remaining,
            pending_anchor_idx=self.goal.pending_anchor_idx,
        )
        return WorldState(
            level_name=self.level_name,
            subtitle=self.subtitle,
            width=self.width,
            height=self.height,
            spawn=self.spawn,
            active_spawn=self.active_spawn,
            goal=cloned_goal,
            player=cloned_player,
            static_solids=self.static_solids,
            floors=[
                FloorSegmentState(
                    entity_id=f.entity_id,
                    rect=f.rect.copy(),
                    base_rect=f.base_rect.copy(),
                    collapsible=f.collapsible,
                    slide_dx=f.slide_dx,
                    recover_seconds=f.recover_seconds,
                    ai_controllable=f.ai_controllable,
                    phase=f.phase,
                    telegraph_remaining=f.telegraph_remaining,
                    open_remaining=f.open_remaining,
                )
                for f in self.floors
            ],
            walls=[
                WallState(
                    entity_id=w.entity_id,
                    rect=w.rect.copy(),
                    base_rect=w.base_rect.copy(),
                    min_offset_x=w.min_offset_x,
                    max_offset_x=w.max_offset_x,
                    min_offset_y=w.min_offset_y,
                    max_offset_y=w.max_offset_y,
                    target_offset_x=w.target_offset_x,
                    target_offset_y=w.target_offset_y,
                    move_speed=w.move_speed,
                    ai_controllable=w.ai_controllable,
                    phase=w.phase,
                    telegraph_remaining=w.telegraph_remaining,
                )
                for w in self.walls
            ],
            spikes=[
                SpikeState(
                    entity_id=s.entity_id,
                    rect=s.rect.copy(),
                    direction=s.direction,
                    ai_controllable=s.ai_controllable,
                    phase=s.phase,
                    telegraph_remaining=s.telegraph_remaining,
                    active_remaining=s.active_remaining,
                    cooldown_remaining=s.cooldown_remaining,
                )
                for s in self.spikes
            ],
            platforms=[
                MovingPlatformState(
                    entity_id=pl.entity_id,
                    rect=pl.rect.copy(),
                    base_rect=pl.base_rect.copy(),
                    min_x=pl.min_x,
                    max_x=pl.max_x,
                    vx=pl.vx,
                    ai_controllable=pl.ai_controllable,
                )
                for pl in self.platforms
            ],
            stairs=[
                StairState(
                    entity_id=st.entity_id,
                    rect=st.rect.copy(),
                    extended=st.extended,
                    ai_controllable=st.ai_controllable,
                    pending_extended=st.pending_extended,
                    telegraph_remaining=st.telegraph_remaining,
                )
                for st in self.stairs
            ],
            saws=[
                SawbladeState(
                    entity_id=sw.entity_id,
                    x=sw.x,
                    y=sw.y,
                    start_x=sw.start_x,
                    start_y=sw.start_y,
                    end_x=sw.end_x,
                    end_y=sw.end_y,
                    radius=sw.radius,
                    speed=sw.speed,
                    progress=sw.progress,
                    direction=sw.direction,
                    angle_deg=sw.angle_deg,
                    ai_controllable=sw.ai_controllable,
                )
                for sw in self.saws
            ],
            checkpoints=[
                CheckpointState(
                    entity_id=cp.entity_id,
                    rect=cp.rect.copy(),
                    activated=cp.activated,
                )
                for cp in self.checkpoints
            ],
            fake_blocks=[
                FakeBlockState(
                    entity_id=fb.entity_id,
                    rect=fb.rect.copy(),
                    kind=fb.kind,
                    revealed=fb.revealed,
                )
                for fb in self.fake_blocks
            ],
            camera=CameraState(
                x=self.camera.x,
                y=self.camera.y,
                viewport_w=self.camera.viewport_w,
                viewport_h=self.camera.viewport_h,
            ),
            theme=self.theme,
            taunts=self.taunts,
            events=[],
            elapsed_time=self.elapsed_time,
            attempts=self.attempts,
            deaths=self.deaths,
            last_taunt=self.last_taunt,
        )
