"""Nimble explorer player physics, AABB collision, dash trail, and animation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..math_utils import RectF, Vec2, clamp, lerpf, move_toward, signf

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager
    from ..game_state import GameState

MOVE_SPEED = 305.0
GROUND_ACCEL = 3400.0
GROUND_DECEL = 4000.0
AIR_ACCEL = 2300.0
AIR_DECEL = 1550.0
JUMP_SPEED = 565.0
GRAVITY_ACCEL = 1420.0
MAX_FALL_SPEED = 770.0
COYOTE_TIME = 0.12
JUMP_BUFFER_TIME = 0.13
DASH_SPEED = 680.0
DASH_DURATION = 0.145
DASH_COOLDOWN = 0.70
SPRITE_SCALE = 0.228

PLAYER_HALF_W = 10.0
PLAYER_HEIGHT = 46.0


@dataclass
class DashGhost:
    pos: Vec2
    anim: str
    frame: int
    facing: int
    gravity_dir: int
    squash: Vec2
    alpha: float = 0.52


class PlayerExplorer:
    """Explorer character with responsive platformer physics, dash, and gravity flip."""

    def __init__(
        self,
        spawn_pos: Vec2,
        game_state: GameState | None = None,
        audio: AudioManager | None = None,
    ) -> None:
        self.spawn_position = spawn_pos
        self.position = spawn_pos
        self.velocity = Vec2(0.0, 0.0)
        self.game_state = game_state
        self.audio = audio

        self.gravity_dir: int = 1
        self.is_dead: bool = False
        self.is_locked: bool = False
        self.on_floor: bool = False
        self.ground_collider: Any = None

        self._coyote_timer: float = 0.0
        self._jump_buffer_timer: float = 0.0
        self._dash_timer: float = 0.0
        self._dash_cooldown_timer: float = 0.0
        self._dash_dir: int = 1
        self._trail_accum: float = 0.0
        self._was_on_floor: bool = False
        self._facing: int = 1
        self._air_debounce: int = 0
        self._squash: Vec2 = Vec2(1.0, 1.0)
        self._visual_scale_y: float = 1.0
        self._last_dash_ratio: float = 1.0

        self.anim: str = "idle"
        self.anim_time: float = 0.0
        self.anim_frame: int = 0
        self.afterimages: list[DashGhost] = []

        self.bot_controlled: bool = False
        self._bot_move: float = 0.0
        self._bot_jump_pressed: bool = False
        self._bot_jump_released: bool = False
        self._bot_dash_pressed: bool = False

        self.on_died: list[Callable[[str], None]] = []
        if self.game_state is not None:
            self.game_state.emit_dash_state(1.0, True)

    @property
    def aabb(self) -> RectF:
        return RectF(
            self.position.x - PLAYER_HALF_W,
            self.position.y - PLAYER_HEIGHT,
            PLAYER_HALF_W * 2.0,
            PLAYER_HEIGHT,
        )

    def set_bot_input(
        self,
        move_axis: float,
        jump_pressed: bool,
        jump_released: bool,
        dash_pressed: bool,
    ) -> None:
        self._bot_move = clamp(move_axis, -1.0, 1.0)
        self._bot_jump_pressed = jump_pressed
        self._bot_jump_released = jump_released
        self._bot_dash_pressed = dash_pressed

    def physics_step(
        self,
        delta: float,
        move_input: float,
        jump_just_pressed: bool,
        jump_just_released: bool,
        dash_just_pressed: bool,
        solid_rects: list[tuple[RectF, Any]],
    ) -> None:
        # Fade existing afterimages even during death/lock
        for g in self.afterimages:
            g.alpha -= delta / 0.20
        self.afterimages = [g for g in self.afterimages if g.alpha > 0.01]

        # Carry along moving ground collider (TrapPlatform / TrapWall)
        if not self.is_dead and not self.is_locked and self.on_floor and self.ground_collider is not None:
            cd = getattr(self.ground_collider, "frame_delta", Vec2(0.0, 0.0))
            if cd.x != 0.0 or cd.y != 0.0:
                self.position = self.position + cd

        if self.is_dead or self.is_locked:
            if self.is_dead:
                vy = self.velocity.y + GRAVITY_ACCEL * float(self.gravity_dir) * delta
                self.velocity = Vec2(self.velocity.x, vy)
                self.position = self.position + self.velocity * delta
            return

        self._squash = self._squash.lerp(Vec2(1.0, 1.0), clamp(16.0 * delta, 0.0, 1.0))
        self._visual_scale_y = lerpf(
            self._visual_scale_y, float(self.gravity_dir), clamp(18.0 * delta, 0.0, 1.0)
        )

        if self._dash_cooldown_timer > 0.0:
            self._dash_cooldown_timer = max(0.0, self._dash_cooldown_timer - delta)
        dash_ratio = 1.0 - (self._dash_cooldown_timer / DASH_COOLDOWN)
        if abs(dash_ratio - self._last_dash_ratio) > 0.02 or (
            self._dash_cooldown_timer <= 0.0 and self._last_dash_ratio < 1.0
        ):
            self._last_dash_ratio = dash_ratio
            if self.game_state is not None:
                self.game_state.emit_dash_state(dash_ratio, self._dash_cooldown_timer <= 0.0)

        if self.on_floor and not self._was_on_floor and abs(self.velocity.y) > 90.0:
            if self.audio is not None:
                self.audio.play_sfx("land", 0.08, -3.0)
            self._squash = Vec2(1.16, 0.85)
        self._was_on_floor = self.on_floor

        if self.on_floor:
            self._coyote_timer = COYOTE_TIME
            self._air_debounce = 0
        else:
            self._coyote_timer = max(0.0, self._coyote_timer - delta)
            self._air_debounce = min(10, self._air_debounce + 1)

        if self.bot_controlled:
            move_input = self._bot_move
            jump_just_pressed = self._bot_jump_pressed
            jump_just_released = self._bot_jump_released
            dash_just_pressed = self._bot_dash_pressed
            self._bot_jump_pressed = False
            self._bot_jump_released = False
            self._bot_dash_pressed = False

        if jump_just_pressed:
            self._jump_buffer_timer = JUMP_BUFFER_TIME
        else:
            self._jump_buffer_timer = max(0.0, self._jump_buffer_timer - delta)

        if abs(move_input) > 0.05:
            self._facing = 1 if move_input > 0.0 else -1

        # Quick Dash
        if dash_just_pressed and self._dash_timer <= 0.0 and self._dash_cooldown_timer <= 0.0:
            self._dash_dir = (1 if move_input > 0.0 else -1) if abs(move_input) > 0.05 else self._facing
            self._facing = self._dash_dir
            self._dash_timer = DASH_DURATION
            self._dash_cooldown_timer = DASH_COOLDOWN
            self._last_dash_ratio = 0.0
            self._trail_accum = 0.0
            self._squash = Vec2(1.22, 0.80)
            self.velocity = Vec2(float(self._dash_dir) * DASH_SPEED, 0.0)
            if self.audio is not None:
                self.audio.play_sfx("dash", 0.08, -1.0)
            if self.game_state is not None:
                self.game_state.emit_dash_state(0.0, False)
            self._spawn_dash_afterimage()

        if self._dash_timer > 0.0:
            self._dash_timer -= delta
            self.velocity = Vec2(float(self._dash_dir) * DASH_SPEED, 0.0)
            self._trail_accum += delta
            if self._trail_accum >= 0.032:
                self._trail_accum = 0.0
                self._spawn_dash_afterimage()
            if self._dash_timer <= 0.0:
                vx = float(self._dash_dir) * MOVE_SPEED * (1.0 if abs(move_input) > 0.05 else 0.72)
                self.velocity = Vec2(vx, self.velocity.y)
            self._move_and_slide(delta, solid_rects)
            self._update_animation(delta)
            return

        # Horizontal acceleration / deceleration
        vx = self.velocity.x
        vy = self.velocity.y
        target_vx = move_input * MOVE_SPEED
        accel = GROUND_ACCEL if self.on_floor else AIR_ACCEL
        decel = GROUND_DECEL if self.on_floor else AIR_DECEL
        if abs(move_input) > 0.05:
            if self.on_floor and signf(move_input) != signf(vx) and abs(vx) > 30.0:
                accel *= 1.45
            vx = move_toward(vx, target_vx, accel * delta)
        else:
            vx = move_toward(vx, 0.0, decel * delta)

        # Jump with coyote time & jump buffer
        if self._jump_buffer_timer > 0.0 and self._coyote_timer > 0.0:
            vy = -JUMP_SPEED * float(self.gravity_dir)
            self._jump_buffer_timer = 0.0
            self._coyote_timer = 0.0
            self._air_debounce = 4
            self._squash = Vec2(0.84, 1.18)
            if self.audio is not None:
                self.audio.play_sfx("jump", 0.07)

        if jump_just_released and vy * float(self.gravity_dir) < -85.0:
            vy *= 0.46

        # Gravity with apex hang & crisp fall
        grav_mult = 1.0
        if not self.on_floor:
            if abs(vy) < 95.0:
                grav_mult = 0.62
            elif vy * float(self.gravity_dir) > 0.0:
                grav_mult = 1.12
        vy += GRAVITY_ACCEL * grav_mult * float(self.gravity_dir) * delta
        if self.gravity_dir > 0:
            vy = min(vy, MAX_FALL_SPEED)
        else:
            vy = max(vy, -MAX_FALL_SPEED)

        self.velocity = Vec2(vx, vy)
        self._move_and_slide(delta, solid_rects)
        self._update_animation(delta)

    def _move_and_slide(self, delta: float, solid_rects: list[tuple[RectF, Any]]) -> None:
        px, py = self.position.x, self.position.y
        vx, vy = self.velocity.x, self.velocity.y

        # Horizontal step
        px += vx * delta
        box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)
        for sr, _owner in solid_rects:
            if box.intersects(sr):
                if vx > 0.0:
                    px = sr.left - PLAYER_HALF_W
                elif vx < 0.0:
                    px = sr.right + PLAYER_HALF_W
                else:
                    # Push out horizontally if wall slid into player
                    overlap_l = box.right - sr.left
                    overlap_r = sr.right - box.left
                    px += -overlap_l if overlap_l < overlap_r else overlap_r
                vx = 0.0
                box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)

        # Vertical step
        py += vy * delta
        self.on_floor = False
        self.ground_collider = None
        box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)
        for sr, owner in solid_rects:
            if box.intersects(sr):
                if vy > 0.0 or (vy == 0.0 and self.gravity_dir > 0 and (box.bottom - sr.top) < 16.0):
                    py = sr.top
                    if self.gravity_dir > 0:
                        self.on_floor = True
                        self.ground_collider = owner
                    vy = 0.0
                elif vy < 0.0 or (vy == 0.0 and self.gravity_dir < 0 and (sr.bottom - box.top) < 16.0):
                    py = sr.bottom + PLAYER_HEIGHT
                    if self.gravity_dir < 0:
                        self.on_floor = True
                        self.ground_collider = owner
                    vy = 0.0
                box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)

        # Slight 1px floor contact probe so standing still keeps on_floor=True
        if not self.on_floor and vy * float(self.gravity_dir) >= -1e-4:
            probe_y = py + 1.5 if self.gravity_dir > 0 else py - 1.5
            probe_box = RectF(
                px - PLAYER_HALF_W + 1.0, probe_y - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0 - 2.0, PLAYER_HEIGHT
            )
            for sr, owner in solid_rects:
                if probe_box.intersects(sr):
                    self.on_floor = True
                    self.ground_collider = owner
                    break

        self.position = Vec2(px, py)
        self.velocity = Vec2(vx, vy)

    def _spawn_dash_afterimage(self) -> None:
        self.afterimages.append(
            DashGhost(
                pos=self.position,
                anim=self.anim,
                frame=self.anim_frame,
                facing=self._facing,
                gravity_dir=self.gravity_dir,
                squash=self._squash,
                alpha=0.52,
            )
        )

    def _update_animation(self, delta: float) -> None:
        if self.is_dead:
            self.anim = "bonk"
            return
        if not self.on_floor and self._air_debounce >= 2:
            self.anim = "jump"
            self.anim_frame = 0
        elif abs(self.velocity.x) > 18.0:
            self.anim = "run"
            speed_scale = clamp(abs(self.velocity.x) / MOVE_SPEED, 0.65, 1.45)
            self.anim_time += delta * 13.0 * speed_scale
            self.anim_frame = int(self.anim_time) % 16
        else:
            self.anim = "idle"
            self.anim_frame = 0

    def set_gravity_dir(self, new_dir: int) -> None:
        clamped = 1 if new_dir >= 0 else -1
        if clamped == self.gravity_dir:
            return
        self.gravity_dir = clamped
        self.velocity = Vec2(self.velocity.x, self.velocity.y * 0.25)
        self._coyote_timer = 0.0

    def die(self, reason: str = "trap") -> None:
        if self.is_dead or self.is_locked:
            return
        self.is_dead = True
        self._dash_timer = 0.0
        self.velocity = Vec2(-float(self._facing) * 90.0, -340.0 * float(self.gravity_dir))
        self.anim = "bonk"
        if self.audio is not None:
            self.audio.play_sfx("death", 0.05, 5.0)
        for cb in self.on_died:
            cb(reason)

    def respawn(self) -> None:
        self.is_dead = False
        self.is_locked = False
        self.gravity_dir = 1
        self._visual_scale_y = 1.0
        self._squash = Vec2(1.0, 1.0)
        self.velocity = Vec2(0.0, 0.0)
        self.position = self.spawn_position
        self.on_floor = False
        self.ground_collider = None
        self._coyote_timer = 0.0
        self._jump_buffer_timer = 0.0
        self._dash_timer = 0.0
        self._dash_cooldown_timer = 0.0
        self._last_dash_ratio = 1.0
        self._was_on_floor = False
        self.anim = "idle"
        self.afterimages.clear()
        if self.game_state is not None:
            self.game_state.emit_dash_state(1.0, True)

    def _get_anim_surface(
        self,
        assets: AssetManager,
        anim: str,
        frame: int,
        facing: int,
        gravity_dir: int,
        squash: Vec2,
    ) -> pygame.Surface:
        if anim == "run" and assets.walk_frames:
            raw = assets.walk_frames[frame % len(assets.walk_frames)]
        elif anim == "jump":
            raw = assets.get_image("sprites/explorer_jump.png")
        elif anim == "bonk":
            raw = assets.get_image("sprites/explorer_bonk.png")
        else:
            raw = assets.get_image("sprites/explorer.png")

        rw, rh = raw.get_size()
        sw = max(4, int(round(rw * SPRITE_SCALE * squash.x)))
        sh = max(4, int(round(rh * SPRITE_SCALE * squash.y)))
        surf = pygame.transform.smoothscale(raw, (sw, sh))
        if facing < 0 or gravity_dir < 0:
            surf = pygame.transform.flip(surf, facing < 0, gravity_dir < 0)
        return surf

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        for ghost in self.afterimages:
            g_surf = self._get_anim_surface(
                assets, ghost.anim, ghost.frame, ghost.facing, ghost.gravity_dir, ghost.squash
            )
            g_surf = assets.tint_surface(g_surf, (115, 235, 255, int(clamp(ghost.alpha, 0.0, 1.0) * 255)))
            pivot_y = ghost.pos.y - 23.0
            sprite_y = pivot_y + (-6.0 * float(ghost.gravity_dir))
            rect = g_surf.get_rect(center=(int(round(ghost.pos.x)), int(round(sprite_y))))
            surface.blit(g_surf, rect)

        flip_y = self._visual_scale_y < 0.0
        p_surf = self._get_anim_surface(
            assets,
            self.anim,
            self.anim_frame,
            self._facing,
            -1 if flip_y else 1,
            self._squash,
        )
        if self._dash_timer > 0.0 and not self.is_dead:
            p_surf = assets.tint_surface(p_surf, (191, 250, 255, 255))
        pivot_y = self.position.y - 23.0
        sprite_y = pivot_y + (-6.0 * (-1.0 if flip_y else 1.0))
        rect = p_surf.get_rect(center=(int(round(self.position.x)), int(round(sprite_y))))
        surface.blit(p_surf, rect)
