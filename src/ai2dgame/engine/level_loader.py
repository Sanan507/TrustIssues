"""Pydantic-validated JSON level loader for Level Devil object-affordance maps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ai2dgame.config import PLAYER_HEIGHT, PLAYER_WIDTH, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.engine.models import (
    CameraState,
    CheckpointState,
    FakeBlockState,
    FloorSegmentState,
    GoalDoorState,
    MovingPlatformState,
    PlayerState,
    Rect,
    SawbladeState,
    SpikeState,
    StairState,
    WallState,
    WorldState,
)


class RectSchema(BaseModel):
    x: float
    y: float
    w: float = Field(gt=0)
    h: float = Field(gt=0)


class PointSchema(BaseModel):
    x: float
    y: float


class FloorSchema(RectSchema):
    id: str
    collapsible: bool = True
    slide_dx: float = 0.0
    recover_seconds: float = Field(default=2.0, gt=0)
    ai_controllable: bool = True


class WallSchema(RectSchema):
    id: str
    min_offset_x: float = -120.0
    max_offset_x: float = 120.0
    min_offset_y: float = -120.0
    max_offset_y: float = 120.0
    move_speed: float = Field(default=380.0, gt=0)
    ai_controllable: bool = True


class SpikeSchema(RectSchema):
    id: str
    direction: Literal["up", "down", "left", "right"] = "up"
    ai_controllable: bool = True


class PlatformSchema(RectSchema):
    id: str
    min_x: float
    max_x: float
    vx: float = 95.0
    ai_controllable: bool = True


class StairSchema(RectSchema):
    id: str
    extended: bool = True
    ai_controllable: bool = True


class SawSchema(BaseModel):
    id: str
    x: float
    y: float
    end_x: float
    end_y: float
    radius: float = Field(default=16.0, gt=0)
    speed: float = Field(default=140.0, ge=0)
    ai_controllable: bool = True


class CheckpointSchema(RectSchema):
    id: str


class FakeBlockSchema(RectSchema):
    id: str
    kind: Literal["hidden", "passable"] = "passable"


class GoalSchema(RectSchema):
    alt_anchors: list[PointSchema] = Field(default_factory=list)


class LevelSchema(BaseModel):
    name: str
    subtitle: str = ""
    theme: str = "amber_crypt"
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    spawn: PointSchema
    goal: GoalSchema
    solids: list[RectSchema] = Field(default_factory=list)
    floors: list[FloorSchema] = Field(default_factory=list)
    walls: list[WallSchema] = Field(default_factory=list)
    spikes: list[SpikeSchema] = Field(default_factory=list)
    platforms: list[PlatformSchema] = Field(default_factory=list)
    stairs: list[StairSchema] = Field(default_factory=list)
    saws: list[SawSchema] = Field(default_factory=list)
    checkpoints: list[CheckpointSchema] = Field(default_factory=list)
    fake_blocks: list[FakeBlockSchema] = Field(default_factory=list)
    taunts: list[str] = Field(default_factory=list)


def _to_rect(item: RectSchema) -> Rect:
    return Rect(x=item.x, y=item.y, width=item.w, height=item.h)


def discover_levels(levels_dir: str | Path) -> list[Path]:
    """Return sorted campaign level JSON files from levels_dir."""
    directory = Path(levels_dir)
    return sorted(directory.glob("level_*.json"))


def load_level(path: str | Path) -> WorldState:
    """Validate and load a level JSON file into a fresh WorldState."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    schema = LevelSchema.model_validate(raw)

    spawn = (schema.spawn.x, schema.spawn.y)
    player = PlayerState(rect=Rect(spawn[0], spawn[1], PLAYER_WIDTH, PLAYER_HEIGHT))
    goal_rect = _to_rect(schema.goal)
    camera = CameraState(viewport_w=SCREEN_WIDTH, viewport_h=SCREEN_HEIGHT)
    camera.snap(player.rect.center_x, player.rect.center_y, schema.width, schema.height)

    return WorldState(
        level_name=schema.name,
        subtitle=schema.subtitle,
        width=schema.width,
        height=schema.height,
        spawn=spawn,
        active_spawn=spawn,
        goal=GoalDoorState(
            rect=goal_rect,
            base_rect=goal_rect.copy(),
            alt_anchors=[(p.x, p.y) for p in schema.goal.alt_anchors],
        ),
        player=player,
        camera=camera,
        theme=schema.theme,
        static_solids=[_to_rect(s) for s in schema.solids],
        floors=[
            FloorSegmentState(
                entity_id=f.id,
                rect=_to_rect(f),
                base_rect=_to_rect(f),
                collapsible=f.collapsible,
                slide_dx=f.slide_dx,
                recover_seconds=f.recover_seconds,
                ai_controllable=f.ai_controllable,
            )
            for f in schema.floors
        ],
        walls=[
            WallState(
                entity_id=w.id,
                rect=_to_rect(w),
                base_rect=_to_rect(w),
                min_offset_x=w.min_offset_x,
                max_offset_x=w.max_offset_x,
                min_offset_y=w.min_offset_y,
                max_offset_y=w.max_offset_y,
                move_speed=w.move_speed,
                ai_controllable=w.ai_controllable,
            )
            for w in schema.walls
        ],
        spikes=[
            SpikeState(
                entity_id=s.id,
                rect=_to_rect(s),
                direction=s.direction,
                ai_controllable=s.ai_controllable,
            )
            for s in schema.spikes
        ],
        platforms=[
            MovingPlatformState(
                entity_id=p.id,
                rect=_to_rect(p),
                base_rect=_to_rect(p),
                min_x=p.min_x,
                max_x=p.max_x,
                vx=p.vx,
                ai_controllable=p.ai_controllable,
            )
            for p in schema.platforms
        ],
        stairs=[
            StairState(
                entity_id=s.id,
                rect=_to_rect(s),
                extended=s.extended,
                ai_controllable=s.ai_controllable,
            )
            for s in schema.stairs
        ],
        saws=[
            SawbladeState(
                entity_id=saw.id,
                x=saw.x,
                y=saw.y,
                start_x=saw.x,
                start_y=saw.y,
                end_x=saw.end_x,
                end_y=saw.end_y,
                radius=saw.radius,
                speed=saw.speed,
                ai_controllable=saw.ai_controllable,
            )
            for saw in schema.saws
        ],
        checkpoints=[
            CheckpointState(entity_id=c.id, rect=_to_rect(c))
            for c in schema.checkpoints
        ],
        fake_blocks=[
            FakeBlockState(entity_id=fb.id, rect=_to_rect(fb), kind=fb.kind)
            for fb in schema.fake_blocks
        ],
        taunts=schema.taunts
        or [
            "Trust nothing, especially the floor.",
            "Almost made it!",
            "The AI sends its regards.",
        ],
    )
