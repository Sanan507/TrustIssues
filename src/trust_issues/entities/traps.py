"""Dynamic trap entities: TrapFloor, TrapSpike, TrapWall, TrapPlatform, TrapStairs."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..ai.adaptive_ai_brain import AdaptiveAIBrain
from ..math_utils import (
    RectF,
    Vec2,
    clamp,
    ease_in_quad,
    ease_out_back,
    ease_out_quad,
    lerpf,
)

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager


class TrapFloor:
    """Collapsible floor bridge controlled by HoleAgent / TrapDirector."""

    def __init__(self, audio: AudioManager | None = None) -> None:
        self.audio = audio
        self.visible: bool = True
        self.position: Vec2 = Vec2(0.0, 0.0)
        self.width_tiles: int = 2
        self.depth_tiles: int = 1
        self.trigger_on_step: bool = True
        self.telegraph_time: float = 0.28
        self.respawn_delay: float = 2.4
        self.group_id: str = "default"
        self.role: str = "primary"
        self.trigger_range: float = 95.0

        self.state: str = "SOLID"
        self._timer: float = 0.0
        self._anim_t: float = 0.0
        self._anim_kind: str = ""
        self._visual_offset: Vec2 = Vec2(0.0, 0.0)
        self._modulate: tuple[int, int, int, int] = (255, 255, 255, 255)
        self._player_was_stepping: bool = False
        self.on_step_triggered: list[Callable[[TrapFloor], None]] = []

    def configure_and_reset(
        self,
        new_pos: Vec2,
        new_width_tiles: int,
        new_group_id: str,
        new_role: str,
        new_trigger_range: float,
        new_telegraph_time: float,
        new_trigger_on_step: bool = True,
        new_depth_tiles: int = 1,
    ) -> None:
        self.state = "SOLID"
        self._timer = 0.0
        self._anim_kind = ""
        self.position = new_pos
        self.width_tiles = max(1, new_width_tiles)
        self.depth_tiles = max(1, new_depth_tiles)
        self.group_id = new_group_id
        self.role = new_role
        self.trigger_range = new_trigger_range
        self.telegraph_time = new_telegraph_time
        self.trigger_on_step = new_trigger_on_step
        self._visual_offset = Vec2(0.0, 0.0)
        self._modulate = (255, 255, 255, 255)
        self._player_was_stepping = False

    @property
    def is_solid(self) -> bool:
        return self.visible and self.state in ("SOLID", "TELEGRAPH")

    @property
    def solid_rect(self) -> RectF:
        w = float(max(1, self.width_tiles)) * 40.0
        return RectF(self.position.x - w * 0.5, self.position.y - 20.0, w, 40.0)

    @property
    def step_rect(self) -> RectF:
        w = max(20.0, float(max(1, self.width_tiles)) * 40.0 - 8.0)
        return RectF(self.position.x - w * 0.5, self.position.y - 31.0, w, 14.0)

    def trigger(self, delay_override: float = -1.0) -> None:
        if self.state != "SOLID":
            return
        self.state = "TELEGRAPH"
        self._timer = self.telegraph_time if delay_override < 0.0 else delay_override
        if self.audio is not None:
            self.audio.play_sfx("telegraph", 0.08, -3.0)

    def _drop_open(self) -> None:
        self.state = "OPEN"
        self._timer = self.respawn_delay
        self._anim_kind = "drop"
        self._anim_t = 0.0
        if self.audio is not None:
            self.audio.play_sfx("floor_drop", 0.06)

    def restore(self) -> None:
        if self.state == "SOLID":
            return
        self.state = "SOLID"
        self._visual_offset = Vec2(0.0, 0.0)
        self._anim_kind = "restore"
        self._anim_t = 0.0

    def rewind_reset(self) -> None:
        self.state = "REWINDING"
        self._anim_kind = "rewind"
        self._anim_t = 0.0
        self._modulate = (166, 235, 255, 166)

    def update(self, delta: float, player_aabb: RectF | None = None) -> None:
        if not self.visible:
            return
        if self.trigger_on_step and self.state == "SOLID" and player_aabb is not None:
            stepping = player_aabb.intersects(self.step_rect)
            if stepping and not self._player_was_stepping:
                self.trigger()
                for cb in self.on_step_triggered:
                    cb(self)
            self._player_was_stepping = stepping
        else:
            self._player_was_stepping = False

        if self.state == "TELEGRAPH":
            self._timer -= delta
            pulse = 0.5 + 0.5 * math.sin(self._timer * 36.0)
            g = int(clamp(0.72 - 0.16 * pulse, 0.0, 1.0) * 255)
            b = int(clamp(0.58 - 0.18 * pulse, 0.0, 1.0) * 255)
            self._modulate = (255, g, b, 255)
            self._visual_offset = Vec2(random.uniform(-1.8, 1.8), random.uniform(0.0, 1.5))
            if self._timer <= 0.0:
                self._drop_open()
        elif self.state == "OPEN":
            if self._anim_kind == "drop":
                self._anim_t = min(1.0, self._anim_t + delta / 0.20)
                e = ease_in_quad(self._anim_t)
                self._visual_offset = Vec2(0.0, 48.0 * e)
                self._modulate = (255, 255, 255, int((1.0 - self._anim_t) * 255))
                if self._anim_t >= 1.0:
                    self._anim_kind = ""
            if self.respawn_delay > 0.0:
                self._timer -= delta
                if self._timer <= 0.0:
                    self.restore()
        elif self.state == "SOLID" and self._anim_kind == "restore":
            self._anim_t = min(1.0, self._anim_t + delta / 0.22)
            a = int(lerpf(0.2, 1.0, self._anim_t) * 255)
            self._modulate = (255, 255, 255, a)
            if self._anim_t >= 1.0:
                self._anim_kind = ""
                self._modulate = (255, 255, 255, 255)
        elif self.state == "REWINDING":
            self._anim_t = min(1.0, self._anim_t + delta / 0.38)
            e = ease_out_back(self._anim_t)
            self._visual_offset = Vec2(0.0, lerpf(48.0, 0.0, e))
            self._modulate = (
                int(lerpf(166, 255, self._anim_t)),
                int(lerpf(235, 255, self._anim_t)),
                255,
                int(lerpf(166, 255, self._anim_t)),
            )
            if self._anim_t >= 1.0:
                self.state = "SOLID"
                self._anim_kind = ""
                self._visual_offset = Vec2(0.0, 0.0)
                self._modulate = (255, 255, 255, 255)

    def render(
        self,
        surface: pygame.Surface,
        assets: AssetManager,
        tile_tint: tuple[int, int, int, int] = (255, 255, 255, 255),
        accent_rgb: tuple[int, int, int] | None = None,
    ) -> None:
        if not self.visible or self._modulate[3] <= 2:
            return
        tile = assets.get_scaled("sprites/tile_block.png", 40, 40)
        combined_tint = (
            (tile_tint[0] * self._modulate[0]) // 255,
            (tile_tint[1] * self._modulate[1]) // 255,
            (tile_tint[2] * self._modulate[2]) // 255,
            (tile_tint[3] * self._modulate[3]) // 255,
        )
        if combined_tint != (255, 255, 255, 255):
            tile = assets.tint_surface(tile, combined_tint)
        w = float(max(1, self.width_tiles)) * 40.0
        for r in range(max(1, self.depth_tiles)):
            for c in range(max(1, self.width_tiles)):
                x = self.position.x + float(c) * 40.0 - w * 0.5 + self._visual_offset.x
                y = self.position.y - 20.0 + float(r) * 40.0 + self._visual_offset.y
                ix = int(round(x))
                iy = int(round(y))
                surface.blit(tile, (ix, iy))
                if r == 0 and accent_rgb is not None and self.state in ("SOLID", "TELEGRAPH"):
                    pygame.draw.line(surface, accent_rgb, (ix + 1, iy + 1), (ix + 38, iy + 1), 2)
                if self.state == "TELEGRAPH":
                    # Non-color shape cue: fracture crack polyline + downward warning chevron
                    crack = [
                        (ix + 6, iy + 8),
                        (ix + 16, iy + 18),
                        (ix + 13, iy + 25),
                        (ix + 25, iy + 32),
                        (ix + 34, iy + 22),
                    ]
                    pygame.draw.lines(surface, (28, 16, 14), False, crack, 3)
                    pygame.draw.lines(surface, (255, 224, 152), False, crack, 1)
                    if r == 0:
                        chev = [(ix + 14, iy + 7), (ix + 20, iy + 14), (ix + 26, iy + 7)]
                        pygame.draw.lines(surface, (28, 16, 14), False, chev, 4)
                        pygame.draw.lines(surface, (255, 236, 178), False, chev, 2)


class TrapSpike:
    """Dynamic retractable spike trap controlled by SpikeAgent / TrapDirector."""

    def __init__(self, audio: AudioManager | None = None) -> None:
        self.audio = audio
        self.visible: bool = True
        self.position: Vec2 = Vec2(0.0, 0.0)
        self.span_tiles: int = 1
        self.direction: int = 0  # 0=Up, 1=Down, 2=Left, 3=Right
        self.always_extended: bool = False
        self.group_id: str = "default"
        self.role: str = "primary"
        self.trigger_range: float = 135.0
        self.telegraph_time: float = 0.28
        self.retract_after: float = 1.75

        self.state: str = "RETRACTED"
        self._timer: float = 0.0
        self._vis_local: Vec2 = Vec2(0.0, 15.0)
        self._vis_alpha: float = 0.0
        self._warn_color: tuple[int, int, int, int] = (71, 61, 61, 64)
        self._anim_kind: str = ""
        self._anim_t: float = 0.0
        self._start_vis: Vec2 = Vec2(0.0, 15.0)
        self._start_alpha: float = 0.0

    def configure_and_reset(
        self,
        new_pos: Vec2,
        new_direction: int,
        new_span_tiles: int,
        new_group_id: str,
        new_role: str,
        new_trigger_range: float,
        new_telegraph_time: float,
        new_always_extended: bool = False,
    ) -> None:
        self.position = new_pos
        self.direction = new_direction
        self.span_tiles = max(1, new_span_tiles)
        self.group_id = new_group_id
        self.role = new_role
        self.trigger_range = new_trigger_range
        self.telegraph_time = new_telegraph_time
        self.always_extended = new_always_extended
        self._timer = 0.0
        self._anim_kind = ""
        if self.always_extended:
            self._set_extended_immediate()
        else:
            self._set_retracted_immediate()

    @property
    def is_lethal(self) -> bool:
        return self.visible and self.state == "EXTENDED"

    @property
    def hurt_rect(self) -> RectF:
        target_w = float(max(1, self.span_tiles)) * 40.0 - 12.0
        if self.direction == 0:  # Up
            return RectF(self.position.x - target_w * 0.5, self.position.y - 14.0, target_w, 13.0)
        if self.direction == 1:  # Down
            return RectF(self.position.x - target_w * 0.5, self.position.y + 1.0, target_w, 13.0)
        if self.direction == 2:  # Left
            return RectF(self.position.x - 14.0, self.position.y - target_w * 0.5, 13.0, target_w)
        return RectF(self.position.x + 1.0, self.position.y - target_w * 0.5, 13.0, target_w)

    def _set_retracted_immediate(self) -> None:
        self.state = "RETRACTED"
        self._vis_local = Vec2(0.0, 15.0)
        self._vis_alpha = 0.0
        self._warn_color = (71, 61, 61, 64)

    def _set_extended_immediate(self) -> None:
        self.state = "EXTENDED"
        self._vis_local = Vec2(0.0, 0.0)
        self._vis_alpha = 1.0
        self._warn_color = (242, 89, 64, 0)

    def trigger(self, delay_override: float = -1.0) -> None:
        if self.always_extended or self.state in ("TELEGRAPH", "EXTENDED"):
            return
        self.state = "TELEGRAPH"
        self._timer = self.telegraph_time if delay_override < 0.0 else delay_override
        self._anim_kind = ""
        if self.audio is not None:
            self.audio.play_sfx("telegraph", 0.08, -3.0)

    def _extend(self) -> None:
        self.state = "EXTENDED"
        self._timer = self.retract_after
        self._warn_color = (242, 89, 64, 89)
        self._vis_alpha = 1.0
        self._start_vis = self._vis_local
        self._anim_kind = "extend"
        self._anim_t = 0.0
        if self.audio is not None:
            self.audio.play_sfx("trap_spring", 0.08)

    def retract(self) -> None:
        if self.always_extended or self.state == "RETRACTED":
            return
        self.state = "RETRACTED"
        self._warn_color = (71, 61, 61, 64)
        self._start_vis = self._vis_local
        self._start_alpha = self._vis_alpha
        self._anim_kind = "retract"
        self._anim_t = 0.0

    def rewind_reset(self) -> None:
        if self.always_extended:
            self._set_extended_immediate()
            return
        self.state = "REWINDING"
        self._timer = 0.45
        self._warn_color = (115, 217, 242, 166)
        self._start_vis = self._vis_local
        self._start_alpha = self._vis_alpha
        self._anim_kind = "rewind"
        self._anim_t = 0.0

    def update(self, delta: float) -> None:
        if not self.visible:
            return
        if self.state == "TELEGRAPH":
            self._timer -= delta
            pulse = 0.55 + 0.45 * math.sin(self._timer * 34.0)
            self._warn_color = (255, 115, 64, int(0.90 * pulse * 255))
            self._vis_alpha = 0.85
            self._vis_local = Vec2(random.uniform(-1.5, 1.5), 8.0)
            if self._timer <= 0.0:
                self._extend()
        elif self.state == "EXTENDED":
            if self._anim_kind == "extend":
                self._anim_t = min(1.0, self._anim_t + delta / 0.07)
                self._vis_local = self._start_vis.lerp(Vec2(0.0, 0.0), ease_out_back(self._anim_t))
                if self._anim_t >= 1.0:
                    self._anim_kind = ""
                    self._vis_local = Vec2(0.0, 0.0)
            if not self.always_extended and self.retract_after > 0.0:
                self._timer -= delta
                if self._timer <= 0.0:
                    self.retract()
        elif self.state == "RETRACTED" and self._anim_kind == "retract":
            self._anim_t = min(1.0, self._anim_t + delta / 0.14)
            self._vis_local = self._start_vis.lerp(Vec2(0.0, 15.0), self._anim_t)
            self._vis_alpha = lerpf(self._start_alpha, 0.0, self._anim_t)
            if self._anim_t >= 1.0:
                self._anim_kind = ""
        elif self.state == "REWINDING":
            self._anim_t = min(1.0, self._anim_t + delta / 0.38)
            self._vis_local = self._start_vis.lerp(Vec2(0.0, 15.0), self._anim_t)
            self._vis_alpha = lerpf(self._start_alpha, 0.0, self._anim_t)
            self._timer -= delta
            if self._timer <= 0.0:
                self._set_retracted_immediate()

    @staticmethod
    def _rotate_offset(v: Vec2, direction: int) -> Vec2:
        if direction == 1:
            return Vec2(-v.x, -v.y)
        if direction == 2:
            return Vec2(v.y, -v.x)
        if direction == 3:
            return Vec2(-v.y, v.x)
        return v

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        target_w = int(round(float(max(1, self.span_tiles)) * 40.0))
        # Warning bar
        if self._warn_color[3] > 2:
            wb_w = max(4, target_w - 4)
            wb_h = 6
            if self.direction in (0, 1):
                wb_surf = pygame.Surface((wb_w, wb_h), pygame.SRCALPHA)
                wb_surf.fill(self._warn_color)
                off = self._rotate_offset(Vec2(0.0, -2.0), self.direction)
                rect = wb_surf.get_rect(
                    center=(int(round(self.position.x + off.x)), int(round(self.position.y + off.y)))
                )
                surface.blit(wb_surf, rect)
            else:
                wb_surf = pygame.Surface((wb_h, wb_w), pygame.SRCALPHA)
                wb_surf.fill(self._warn_color)
                off = self._rotate_offset(Vec2(0.0, -2.0), self.direction)
                rect = wb_surf.get_rect(
                    center=(int(round(self.position.x + off.x)), int(round(self.position.y + off.y)))
                )
                surface.blit(wb_surf, rect)

        if self._vis_alpha > 0.02:
            sp = assets.get_scaled("sprites/spike.png", target_w, 22)
            if self.direction == 1:
                sp = pygame.transform.rotate(sp, 180)
            elif self.direction == 2:
                sp = pygame.transform.rotate(sp, 90)
            elif self.direction == 3:
                sp = pygame.transform.rotate(sp, -90)
            if self._vis_alpha < 0.99:
                sp = sp.copy()
                sp.set_alpha(int(clamp(self._vis_alpha, 0.0, 1.0) * 255))
            local_center = Vec2(self._vis_local.x, self._vis_local.y - 11.0)
            world_off = self._rotate_offset(local_center, self.direction)
            rect = sp.get_rect(
                center=(int(round(self.position.x + world_off.x)), int(round(self.position.y + world_off.y)))
            )
            surface.blit(sp, rect)


class TrapWall:
    """Dynamic sliding wall block controlled by WallAgent / TrapDirector."""

    def __init__(self, audio: AudioManager | None = None) -> None:
        self.audio = audio
        self.visible: bool = True
        self.position: Vec2 = Vec2(0.0, 0.0)
        self.home_position: Vec2 = Vec2(0.0, 0.0)
        self.width_tiles: int = 1
        self.height_tiles: int = 2
        self.move_offset: Vec2 = Vec2(0.0, -80.0)
        self.move_duration: float = 0.26
        self.telegraph_time: float = 0.26
        self.auto_return_delay: float = 0.0
        self.group_id: str = "default"
        self.role: str = "primary"
        self.trigger_range: float = 165.0

        self.state: str = "IDLE"
        self.frame_delta: Vec2 = Vec2(0.0, 0.0)
        self._timer: float = 0.0
        self._anim_t: float = 0.0
        self._anim_from: Vec2 = Vec2(0.0, 0.0)
        self._anim_to: Vec2 = Vec2(0.0, 0.0)
        self._anim_dur: float = 0.26
        self._visual_offset: Vec2 = Vec2(0.0, 0.0)
        self._modulate: tuple[int, int, int, int] = (255, 255, 255, 255)

    def configure_and_reset(
        self,
        new_pos: Vec2,
        new_move_offset: Vec2,
        new_w_tiles: int,
        new_h_tiles: int,
        new_group_id: str,
        new_role: str,
        new_trigger_range: float,
        new_telegraph_time: float,
        new_auto_return_delay: float = 0.0,
    ) -> None:
        self.state = "IDLE"
        self._timer = 0.0
        self.position = new_pos
        self.home_position = new_pos
        self.move_offset = new_move_offset
        self.width_tiles = max(1, new_w_tiles)
        self.height_tiles = max(1, new_h_tiles)
        self.group_id = new_group_id
        self.role = new_role
        self.trigger_range = new_trigger_range
        self.telegraph_time = new_telegraph_time
        self.auto_return_delay = new_auto_return_delay
        self.frame_delta = Vec2(0.0, 0.0)
        self._visual_offset = Vec2(0.0, 0.0)
        self._modulate = (255, 255, 255, 255)

    @property
    def solid_rect(self) -> RectF:
        w = float(max(1, self.width_tiles)) * 40.0
        h = float(max(1, self.height_tiles)) * 40.0
        return RectF(self.position.x - w * 0.5, self.position.y - h * 0.5, w, h)

    def trigger(self, delay_override: float = -1.0) -> None:
        if self.state != "IDLE":
            return
        self.state = "TELEGRAPH"
        self._timer = self.telegraph_time if delay_override < 0.0 else delay_override
        if self.audio is not None:
            self.audio.play_sfx("telegraph", 0.06, -4.0)

    def _slide_to_target(self) -> None:
        self.state = "MOVING"
        self._visual_offset = Vec2(0.0, 0.0)
        self._modulate = (242, 230, 245, 255)
        self._anim_from = self.position
        self._anim_to = self.home_position + self.move_offset
        self._anim_dur = max(0.05, self.move_duration)
        self._anim_t = 0.0
        if self.audio is not None:
            self.audio.play_sfx("wall_slide", 0.06)

    def slide_home(self) -> None:
        if self.state == "IDLE":
            return
        self.state = "MOVING_HOME"
        self._visual_offset = Vec2(0.0, 0.0)
        self._modulate = (255, 255, 255, 255)
        self._anim_from = self.position
        self._anim_to = self.home_position
        self._anim_dur = max(0.05, self.move_duration)
        self._anim_t = 0.0
        if self.audio is not None:
            self.audio.play_sfx("wall_slide", 0.06, -3.0)

    def rewind_reset(self) -> None:
        self.state = "REWINDING"
        self._visual_offset = Vec2(0.0, 0.0)
        self._modulate = (173, 235, 255, 255)
        self._anim_from = self.position
        self._anim_to = self.home_position
        self._anim_dur = 0.42
        self._anim_t = 0.0

    def update(self, delta: float) -> None:
        prev_pos = self.position
        if not self.visible:
            self.frame_delta = Vec2(0.0, 0.0)
            return

        if self.state == "TELEGRAPH":
            self._timer -= delta
            pulse = 0.5 + 0.5 * math.sin(self._timer * 32.0)
            g = int(clamp(0.78 - 0.18 * pulse, 0.0, 1.0) * 255)
            b = int(clamp(0.72 - 0.20 * pulse, 0.0, 1.0) * 255)
            self._modulate = (255, g, b, 255)
            self._visual_offset = Vec2(random.uniform(-1.2, 1.2), random.uniform(-1.2, 1.2))
            if self._timer <= 0.0:
                self._slide_to_target()
        elif self.state == "MOVING":
            self._anim_t = min(1.0, self._anim_t + delta / self._anim_dur)
            self.position = self._anim_from.lerp(self._anim_to, ease_out_quad(self._anim_t))
            if self._anim_t >= 1.0:
                self.state = "SHIFTED"
                self._timer = self.auto_return_delay
                self._modulate = (255, 255, 255, 255)
        elif self.state == "MOVING_HOME":
            self._anim_t = min(1.0, self._anim_t + delta / self._anim_dur)
            t = self._anim_t
            ease = 2 * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 2) / 2
            self.position = self._anim_from.lerp(self._anim_to, ease)
            if self._anim_t >= 1.0:
                self.state = "IDLE"
        elif self.state == "SHIFTED":
            if self.auto_return_delay > 0.0:
                self._timer -= delta
                if self._timer <= 0.0:
                    self.slide_home()
        elif self.state == "REWINDING":
            self._anim_t = min(1.0, self._anim_t + delta / self._anim_dur)
            self.position = self._anim_from.lerp(self._anim_to, math.sin(self._anim_t * math.pi * 0.5))
            if self._anim_t >= 1.0:
                self.state = "IDLE"
                self._modulate = (255, 255, 255, 255)

        self.frame_delta = self.position - prev_pos

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        tile = assets.get_scaled("sprites/tile_block.png", 40, 40)
        if self._modulate != (255, 255, 255, 255):
            tile = assets.tint_surface(tile, self._modulate)
        w = float(max(1, self.width_tiles)) * 40.0
        h = float(max(1, self.height_tiles)) * 40.0
        for r in range(max(1, self.height_tiles)):
            for c in range(max(1, self.width_tiles)):
                x = self.position.x + float(c) * 40.0 - w * 0.5 + self._visual_offset.x
                y = self.position.y + float(r) * 40.0 - h * 0.5 + self._visual_offset.y
                surface.blit(tile, (int(round(x)), int(round(y))))


class TrapPlatform:
    """Adaptive moving platform controlled by Kalman + Fuzzy Logic."""

    def __init__(self) -> None:
        self.visible: bool = False
        self.position: Vec2 = Vec2(0.0, 0.0)
        self.home_position: Vec2 = Vec2(0.0, 0.0)
        self.width_tiles: int = 2
        self.patrol_range: Vec2 = Vec2(56.0, 0.0)
        self.patrol_speed: float = 1.65
        self.group_id: str = "platform"

        self.fuzzy_mode: str = "PATROL"
        self.disrupt_strength: float = 0.0
        self.frame_delta: Vec2 = Vec2(0.0, 0.0)
        self._patrol_phase: float = 0.0
        self._target_pos: Vec2 = Vec2(0.0, 0.0)
        self._telegraph_glow: float = 0.0
        self._rewind_timer: float = 0.0
        self.safe_min: Vec2 = Vec2(0.0, 0.0)
        self.safe_max: Vec2 = Vec2(1280.0, 720.0)
        self.speed_mult: float = 1.0

    def configure_and_reset(
        self,
        new_home: Vec2,
        new_width_tiles: int = 2,
        new_patrol_range: Vec2 = Vec2(56.0, 0.0),
        new_group_id: str = "platform",
        safe_min: Vec2 | None = None,
        safe_max: Vec2 | None = None,
        speed_mult: float = 1.0,
    ) -> None:
        self.home_position = new_home
        self.position = new_home
        self._target_pos = new_home
        self.width_tiles = max(2, new_width_tiles)
        self.patrol_range = new_patrol_range
        self.group_id = new_group_id
        self.speed_mult = max(0.5, speed_mult)
        self.patrol_speed = 1.65 * self.speed_mult
        self.fuzzy_mode = "PATROL"
        self.disrupt_strength = 0.0
        self.frame_delta = Vec2(0.0, 0.0)
        self._patrol_phase = random.uniform(0.0, math.tau)
        self._telegraph_glow = 0.0
        self._rewind_timer = 0.0
        # keep fuzzy sliding inside cleared bounds around home
        if safe_min is not None and safe_max is not None:
            self.safe_min = safe_min
            self.safe_max = safe_max
        else:
            self.safe_min = Vec2(new_home.x - new_patrol_range.x, new_home.y - new_patrol_range.y)
            self.safe_max = Vec2(new_home.x + new_patrol_range.x, new_home.y + new_patrol_range.y)

    def get_current_rect(self) -> RectF:
        w = float(max(2, self.width_tiles)) * 40.0
        return RectF(self.position.x - w * 0.5, self.position.y - 11.0, w, 22.0)

    def apply_fuzzy_decision(self, decision: dict[str, Any], delta: float) -> None:
        prev = self.position
        if self._rewind_timer > 0.0:
            self._rewind_timer = max(0.0, self._rewind_timer - delta)
            self.position = self.position.lerp(self.home_position, clamp(8.0 * delta, 0.0, 1.0))
            self.frame_delta = self.position - prev
            return

        self.fuzzy_mode = str(decision.get("mode", "PATROL"))
        self.disrupt_strength = float(decision.get("disrupt_strength", 0.0))

        if self.fuzzy_mode in ("PATROL", "CARRY"):
            self._patrol_phase += self.patrol_speed * delta
            self._target_pos = self.home_position + Vec2(
                math.sin(self._patrol_phase) * self.patrol_range.x * 0.65,
                math.cos(self._patrol_phase) * self.patrol_range.y * 0.5,
            )
            self._telegraph_glow = max(0.0, self._telegraph_glow - delta * 3.0)
        else:
            off: Vec2 = decision.get("target_offset", Vec2(0.0, 0.0))
            self._target_pos = self.home_position + off
            self._telegraph_glow = min(1.0, self._telegraph_glow + delta * 5.0)

        self._target_pos = Vec2(
            clamp(self._target_pos.x, self.safe_min.x, self.safe_max.x),
            clamp(self._target_pos.y, self.safe_min.y, self.safe_max.y),
        )
        base_speed = 215.0 if self.fuzzy_mode == "DISRUPT-SLIDE" else 130.0
        speed = base_speed * self.speed_mult
        next_pos = self.position.move_toward(self._target_pos, speed * delta)
        self.position = Vec2(
            clamp(next_pos.x, self.safe_min.x, self.safe_max.x),
            clamp(next_pos.y, self.safe_min.y, self.safe_max.y),
        )
        self.frame_delta = self.position - prev

    def rewind_reset(self) -> None:
        self._rewind_timer = 0.45
        self.fuzzy_mode = "REWIND"
        self.disrupt_strength = 0.0

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        w = float(max(2, self.width_tiles)) * 40.0
        h = 22
        tile = assets.get_scaled("sprites/tile_block.png", 40, h)
        base_tint = (194, 224, 245, 255)
        if self._rewind_timer > 0.0:
            base_tint = (166, 235, 255, 255)
        elif self._telegraph_glow > 0.05:
            t = self._telegraph_glow * 0.75
            base_tint = (
                int(lerpf(194, 255, t)),
                int(lerpf(224, 199, t)),
                int(lerpf(245, 107, t)),
                255,
            )
        tile = assets.tint_surface(tile, base_tint)
        for c in range(max(2, self.width_tiles)):
            x = self.position.x + float(c) * 40.0 - w * 0.5
            y = self.position.y - h * 0.5
            surface.blit(tile, (int(round(x)), int(round(y))))

        strip_rect = pygame.Rect(
            int(round(self.position.x - w * 0.5 + 3.0)),
            int(round(self.position.y - h * 0.5)),
            int(round(w - 6.0)),
            4,
        )
        pygame.draw.rect(surface, (71, 219, 240), strip_rect)


class TrapStairs:
    """Adaptive 3-step stair manipulator controlled by MCTS + Fairness Gate."""

    STEP_SIZE = Vec2(36.0, 18.0)
    BASE_ANCHORS = (Vec2(-44.0, 24.0), Vec2(0.0, 0.0), Vec2(44.0, -24.0))

    def __init__(self, audio: AudioManager | None = None) -> None:
        self.audio = audio
        self.visible: bool = False
        self.position: Vec2 = Vec2(0.0, 0.0)
        self.group_id: str = "stairs"
        self.trigger_range: float = 195.0
        self.telegraph_time: float = 0.28

        self.state: str = "READY"
        self.active_config_id: int = 0
        self.active_config_name: str = "Full Steps"
        self.last_mcts_score: float = 0.0
        self._pending_config: dict[str, Any] = {}
        self._timer: float = 0.0
        self._cooldown: float = 0.0
        self.shift_cooldown: float = 1.65

        self._step_active: list[bool] = [True, True, True]
        self._step_offsets: list[Vec2] = [Vec2(0.0, 0.0), Vec2(0.0, 0.0), Vec2(0.0, 0.0)]
        self._step_pos_cur: list[Vec2] = list(self.BASE_ANCHORS)
        self._step_pos_from: list[Vec2] = list(self.BASE_ANCHORS)
        self._step_pos_to: list[Vec2] = list(self.BASE_ANCHORS)
        self._step_vis_off: list[Vec2] = [Vec2(0.0, 0.0), Vec2(0.0, 0.0), Vec2(0.0, 0.0)]
        self._step_mod: list[tuple[int, int, int, int]] = [(220, 204, 240, 255)] * 3
        self._anim_t: float = 1.0
        self._anim_dur: float = 0.18

    def configure_and_reset(
        self,
        new_pos: Vec2,
        new_group_id: str = "stairs",
        trigger_range: float = 195.0,
        telegraph_time: float = 0.28,
        shift_cooldown: float = 1.65,
    ) -> None:
        self.position = new_pos
        self.group_id = new_group_id
        self.trigger_range = trigger_range
        self.telegraph_time = telegraph_time
        self.shift_cooldown = shift_cooldown
        self.state = "READY"
        self.active_config_id = 0
        self.active_config_name = "Full Steps"
        self.last_mcts_score = 0.0
        self._pending_config = {}
        self._timer = 0.0
        self._cooldown = 0.0
        self._apply_config_immediate(AdaptiveAIBrain.STAIR_CONFIGS[0])

    def _apply_config_immediate(self, cfg: dict[str, Any]) -> None:
        steps = cfg["steps"]
        for i in range(min(3, len(steps))):
            st = steps[i]
            is_act = bool(st["active"])
            off: Vec2 = st["offset"]
            self._step_active[i] = is_act
            self._step_offsets[i] = off
            target = self.BASE_ANCHORS[i] + off
            self._step_pos_cur[i] = target
            self._step_pos_from[i] = target
            self._step_pos_to[i] = target
            self._step_vis_off[i] = Vec2(0.0, 0.0)
            self._step_mod[i] = (220, 204, 240, 255) if is_act else (140, 148, 173, 41)
        self._anim_t = 1.0

    def can_reconfigure(self) -> bool:
        return self.state == "READY" and self._cooldown <= 0.0

    def request_config(self, mcts_result: dict[str, Any]) -> None:
        if not self.can_reconfigure():
            return
        self._pending_config = mcts_result
        self.state = "TELEGRAPH"
        self._timer = self.telegraph_time
        if self.audio is not None:
            self.audio.play_sfx("telegraph", 0.06, -4.0)

    def _commit_pending_config(self) -> None:
        if not self._pending_config:
            self.state = "READY"
            return
        cfg: dict[str, Any] = self._pending_config["config"]
        self.active_config_id = int(self._pending_config.get("config_id", 0))
        self.active_config_name = str(cfg.get("name", "Shifted"))
        self.last_mcts_score = float(self._pending_config.get("score", 0.0))
        self.state = "SHIFTED"
        self._timer = 0.35
        if self.audio is not None:
            self.audio.play_sfx("wall_slide", 0.08, -3.5)

        steps = cfg["steps"]
        for i in range(min(3, len(steps))):
            st = steps[i]
            is_act = bool(st["active"])
            off: Vec2 = st["offset"]
            self._step_active[i] = is_act
            self._step_offsets[i] = off
            self._step_vis_off[i] = Vec2(0.0, 0.0)
            self._step_pos_from[i] = self._step_pos_cur[i]
            self._step_pos_to[i] = self.BASE_ANCHORS[i] + off
            self._step_mod[i] = (220, 204, 240, 255) if is_act else (140, 148, 173, 41)
        self._anim_t = 0.0
        self._anim_dur = 0.18

    def get_step_rects_for_config(self, cfg: dict[str, Any]) -> list[RectF]:
        out: list[RectF] = []
        steps = cfg.get("steps", [])
        for i in range(min(3, len(steps))):
            st = steps[i]
            if bool(st["active"]):
                center = self.position + self.BASE_ANCHORS[i] + st["offset"]
                out.append(
                    RectF(
                        center.x - self.STEP_SIZE.x * 0.5,
                        center.y - self.STEP_SIZE.y * 0.5,
                        self.STEP_SIZE.x,
                        self.STEP_SIZE.y,
                    )
                )
        return out

    def get_current_step_rects(self) -> list[RectF]:
        if not self.visible:
            return []
        out: list[RectF] = []
        for i in range(3):
            if self._step_active[i]:
                center = self.position + self._step_pos_cur[i]
                out.append(
                    RectF(
                        center.x - self.STEP_SIZE.x * 0.5,
                        center.y - self.STEP_SIZE.y * 0.5,
                        self.STEP_SIZE.x,
                        self.STEP_SIZE.y,
                    )
                )
        return out

    def rewind_reset(self) -> None:
        self.state = "REWINDING"
        self._timer = 0.42
        self._cooldown = 0.0
        self.active_config_id = 0
        self.active_config_name = "Full Steps"
        self._pending_config = {}
        for i in range(3):
            self._step_active[i] = True
            self._step_offsets[i] = Vec2(0.0, 0.0)
            self._step_vis_off[i] = Vec2(0.0, 0.0)
            self._step_pos_from[i] = self._step_pos_cur[i]
            self._step_pos_to[i] = self.BASE_ANCHORS[i]
            self._step_mod[i] = (173, 235, 255, 255)
        self._anim_t = 0.0
        self._anim_dur = 0.36

    def update(self, delta: float) -> None:
        if not self.visible:
            return
        if self._cooldown > 0.0:
            self._cooldown = max(0.0, self._cooldown - delta)

        if self._anim_t < 1.0:
            self._anim_t = min(1.0, self._anim_t + delta / self._anim_dur)
            e = ease_out_back(self._anim_t) if self.state == "REWINDING" else ease_out_quad(self._anim_t)
            for i in range(3):
                self._step_pos_cur[i] = self._step_pos_from[i].lerp(self._step_pos_to[i], e)

        if self.state == "TELEGRAPH":
            self._timer -= delta
            pulse = 0.5 + 0.5 * math.sin(self._timer * 34.0)
            g = int(clamp(0.78 - 0.15 * pulse, 0.0, 1.0) * 255)
            for i in range(3):
                self._step_mod[i] = (255, g, 115, 255)
                self._step_vis_off[i] = Vec2(random.uniform(-1.4, 1.4), random.uniform(-1.0, 1.0))
            if self._timer <= 0.0:
                self._commit_pending_config()
        elif self.state == "SHIFTED":
            self._timer -= delta
            if self._timer <= 0.0:
                self.state = "READY"
                self._cooldown = self.shift_cooldown
        elif self.state == "REWINDING":
            self._timer -= delta
            if self._timer <= 0.0:
                self.state = "READY"
                for i in range(3):
                    self._step_mod[i] = (220, 204, 240, 255)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        sw = int(self.STEP_SIZE.x)
        sh = int(self.STEP_SIZE.y)
        base_tile = assets.get_scaled("sprites/tile_block.png", sw, sh)
        pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.014) if pygame.get_init() else 0.7

        for i in range(3):
            center = self.position + self._step_pos_cur[i] + self._step_vis_off[i]
            cx = int(round(center.x))
            cy = int(round(center.y))
            rect = pygame.Rect(cx - sw // 2, cy - sh // 2, sw, sh)

            if not self._step_active[i]:
                # Ghost dashed slot outline for inactive stair steps
                ghost = pygame.Surface((sw + 4, sh + 4), pygame.SRCALPHA)
                inner = pygame.Rect(2, 2, sw, sh)
                pygame.draw.rect(ghost, (22, 28, 42, 68), inner, border_radius=3)
                dash = 5
                gap = 4
                dash_col = (158, 174, 206, 138)
                x = inner.left
                while x < inner.right:
                    x2 = min(inner.right, x + dash)
                    pygame.draw.line(ghost, dash_col, (x, inner.top), (x2, inner.top), 1)
                    pygame.draw.line(ghost, dash_col, (x, inner.bottom - 1), (x2, inner.bottom - 1), 1)
                    x += dash + gap
                y = inner.top
                while y < inner.bottom:
                    y2 = min(inner.bottom, y + dash)
                    pygame.draw.line(ghost, dash_col, (inner.left, y), (inner.left, y2), 1)
                    pygame.draw.line(ghost, dash_col, (inner.right - 1, y), (inner.right - 1, y2), 1)
                    y += dash + gap
                surface.blit(ghost, (rect.left - 2, rect.top - 2))
                continue

            # Underside drop shadow
            shadow = pygame.Surface((sw, sh), pygame.SRCALPHA)
            pygame.draw.rect(shadow, (12, 14, 22, 118), shadow.get_rect(), border_radius=3)
            surface.blit(shadow, (rect.left, rect.top + 4))

            # Beveled stone body
            if self.state == "TELEGRAPH":
                tint: tuple[int, int, int, int] = (255, int(lerpf(188, 224, pulse)), 112, 255)
            elif self.state == "REWINDING":
                tint = (168, 232, 255, 255)
            elif self.state == "SHIFTED":
                tint = (232, 222, 248, 255)
            else:
                tint = (204, 198, 212, 255)

            tile = assets.tint_surface(base_tile, tint)
            surface.blit(tile, rect)

            # Stone bevel edges + outer frame
            pygame.draw.rect(surface, (42, 46, 62), rect, width=1, border_radius=2)
            pygame.draw.line(
                surface, (238, 234, 226), (rect.left + 1, rect.top + 4), (rect.left + 1, rect.bottom - 2)
            )
            pygame.draw.line(
                surface, (62, 58, 72), (rect.left + 2, rect.bottom - 2), (rect.right - 2, rect.bottom - 2)
            )
            pygame.draw.line(
                surface, (62, 58, 72), (rect.right - 2, rect.top + 4), (rect.right - 2, rect.bottom - 2)
            )

            # Gold mechanical top trim with specular highlight
            gold_trim = pygame.Rect(rect.left + 1, rect.top + 1, sw - 2, 4)
            pygame.draw.rect(surface, (234, 184, 72), gold_trim)
            pygame.draw.line(
                surface,
                (255, 238, 162),
                (gold_trim.left + 2, gold_trim.top),
                (gold_trim.right - 3, gold_trim.top),
            )

            # Corner brass rivets
            for rx in (rect.left + 4, rect.right - 5):
                pygame.draw.circle(surface, (242, 198, 96), (rx, rect.bottom - 5), 1)

            # Glowing rune strip during telegraph / shift / rewind
            if self.state in ("TELEGRAPH", "SHIFTED", "REWINDING"):
                if self.state == "TELEGRAPH":
                    rune_col = (255, int(lerpf(120, 218, pulse)), 64, int(lerpf(155, 250, pulse)))
                elif self.state == "REWINDING":
                    rune_col = (104, 226, 255, 215)
                else:
                    rune_col = (252, 208, 92, int(lerpf(120, 210, pulse)))
                rune_surf = pygame.Surface((sw - 12, 4), pygame.SRCALPHA)
                pygame.draw.rect(rune_surf, rune_col, rune_surf.get_rect(), border_radius=2)
                surface.blit(rune_surf, (rect.left + 6, rect.centery + 1))
