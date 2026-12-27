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
        initial_facing: int = 1,
    ) -> None:
        self.spawn_position = spawn_pos
        self.position = spawn_pos
        self.velocity = Vec2(0.0, 0.0)
        self.game_state = game_state
        self.audio = audio
        self.initial_facing: int = -1 if initial_facing < 0 else 1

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
        self._facing: int = self.initial_facing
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
        self.on_jump: list[Callable[[Vec2, int], None]] = []
        self.on_land: list[Callable[[Vec2, int, float], None]] = []
        self.on_dash: list[Callable[[Vec2, int], None]] = []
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
            for cb in self.on_dash:
                cb(self.position, self._dash_dir)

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
            self._was_on_floor = self.on_floor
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
            for cb in self.on_jump:
                cb(self.position, self.gravity_dir)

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

        pre_slide_vy = vy
        self.velocity = Vec2(vx, vy)
        self._move_and_slide(delta, solid_rects)
        if not self.is_dead and self.on_floor and not self._was_on_floor and abs(pre_slide_vy) > 90.0:
            if self.audio is not None:
                self.audio.play_sfx("land", 0.08, -3.0)
            self._squash = Vec2(1.16, 0.85)
            for cb in self.on_land:
                cb(self.position, self.gravity_dir, abs(pre_slide_vy))
        self._was_on_floor = self.on_floor
        self._update_animation(delta)

    @staticmethod
    def _is_trap_wall(owner: Any) -> bool:
        return owner is not None and (
            type(owner).__name__ == "TrapWall" or getattr(owner, "move_offset", None) is not None
        )

    @classmethod
    def _is_moving_trap_wall(cls, owner: Any) -> bool:
        if not cls._is_trap_wall(owner):
            return False
        fd = getattr(owner, "frame_delta", None)
        if fd is not None and (abs(fd.x) > 1e-4 or abs(fd.y) > 1e-4):
            return True
        return getattr(owner, "state", "") in ("MOVING", "MOVING_HOME", "REWINDING")

    @staticmethod
    def _check_wall_crush(
        box: RectF,
        axis: str,
        pinch_walls: list[tuple[RectF, Any]],
        solid_rects: list[tuple[RectF, Any]],
    ) -> bool:
        if not pinch_walls:
            return False
        box_cx = box.center.x
        box_cy = box.center.y
        for wall_sr, wall_owner in pinch_walls:
            wall_ox = min(box.right, wall_sr.right) - max(box.left, wall_sr.left)
            wall_oy = min(box.bottom, wall_sr.bottom) - max(box.top, wall_sr.top)
            still_in_wall = wall_ox > 1.5 and wall_oy > 1.5
            for other_sr, other_owner in solid_rects:
                if other_owner is wall_owner and other_sr == wall_sr:
                    continue
                if other_owner is not None and other_owner is wall_owner:
                    continue
                # Direct overlap: pushing out of the moving wall left player pinned inside another solid.
                ox = min(box.right, other_sr.right) - max(box.left, other_sr.left)
                oy = min(box.bottom, other_sr.bottom) - max(box.top, other_sr.top)
                if ox > 1.5 and oy > 1.5:
                    return True
                if axis == "x":
                    vert_shared = (
                        min(box.bottom, wall_sr.bottom, other_sr.bottom)
                        - max(box.top, wall_sr.top, other_sr.top)
                    )
                    if vert_shared > 6.0:
                        if wall_sr.center.x <= other_sr.center.x:
                            h_gap = other_sr.left - wall_sr.right
                        else:
                            h_gap = wall_sr.left - other_sr.right
                        between = min(wall_sr.left, other_sr.left) <= box_cx <= max(
                            wall_sr.right, other_sr.right
                        )
                        if between and (h_gap < 12.0 or still_in_wall):
                            return True
                else:
                    horiz_shared = (
                        min(box.right, wall_sr.right, other_sr.right)
                        - max(box.left, wall_sr.left, other_sr.left)
                    )
                    if horiz_shared > 6.0:
                        if wall_sr.center.y <= other_sr.center.y:
                            v_gap = other_sr.top - wall_sr.bottom
                        else:
                            v_gap = wall_sr.top - other_sr.bottom
                        between = min(wall_sr.top, other_sr.top) <= box_cy <= max(
                            wall_sr.bottom, other_sr.bottom
                        )
                        if between and (v_gap < 12.0 or still_in_wall):
                            return True
        return False

    def _move_and_slide(self, delta: float, solid_rects: list[tuple[RectF, Any]]) -> None:
        px, py = self.position.x, self.position.y
        vx, vy = self.velocity.x, self.velocity.y

        # Horizontal step
        px += vx * delta
        h_walls: list[tuple[RectF, Any]] = []
        box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)
        for sr, owner in solid_rects:
            if box.intersects(sr):
                if self._is_moving_trap_wall(owner):
                    if vx == 0.0:
                        fd = getattr(owner, "frame_delta", Vec2(0.0, 0.0))
                        if abs(fd.y) > abs(fd.x) and abs(fd.y) > 0.01:
                            continue
                    h_walls.append((sr, owner))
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

        if self._check_wall_crush(box, "x", h_walls, solid_rects):
            self.position = Vec2(px, py)
            self.velocity = Vec2(0.0, 0.0)
            self.die("wall")
            return

        # Vertical step
        py += vy * delta
        self.on_floor = False
        self.ground_collider = None
        v_walls: list[tuple[RectF, Any]] = []
        box = RectF(px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT)
        for sr, owner in solid_rects:
            if box.intersects(sr):
                moving_wall = self._is_moving_trap_wall(owner)
                if moving_wall:
                    v_walls.append((sr, owner))
                    fd = getattr(owner, "frame_delta", Vec2(0.0, 0.0))
                    if fd.y > 0.01 and (sr.bottom - box.top) < (box.bottom - sr.top):
                        py = sr.bottom + PLAYER_HEIGHT
                        if self.gravity_dir < 0:
                            self.on_floor = True
                            self.ground_collider = owner
                        vy = 0.0
                        box = RectF(
                            px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT
                        )
                        continue
                    if fd.y < -0.01 and (box.bottom - sr.top) < (sr.bottom - box.top):
                        py = sr.top
                        if self.gravity_dir > 0:
                            self.on_floor = True
                            self.ground_collider = owner
                        vy = 0.0
                        box = RectF(
                            px - PLAYER_HALF_W, py - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT
                        )
                        continue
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

        if self._check_wall_crush(box, "y", v_walls, solid_rects):
            self.position = Vec2(px, py)
            self.velocity = Vec2(0.0, 0.0)
            self.die("wall")
            return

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
        self._facing = self.initial_facing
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
        flip_x = facing < 0
        flip_y = gravity_dir < 0
        if anim == "run" and assets.walk_frames:
            raw = assets.walk_frames[frame % len(assets.walk_frames)]
            rw, rh = raw.get_size()
            sw = max(4, int(round(rw * SPRITE_SCALE * squash.x)))
            sh = max(4, int(round(rh * SPRITE_SCALE * squash.y)))
            return assets.get_walk_frame_scaled(frame, sw, sh, flip_x=flip_x, flip_y=flip_y)
        if anim == "jump":
            rel = "sprites/explorer_jump.png"
        elif anim == "bonk":
            rel = "sprites/explorer_bonk.png"
        else:
            rel = "sprites/explorer.png"
        raw = assets.get_image(rel)
        rw, rh = raw.get_size()
        sw = max(4, int(round(rw * SPRITE_SCALE * squash.x)))
        sh = max(4, int(round(rh * SPRITE_SCALE * squash.y)))
        return assets.get_sprite_scaled_cached(rel, sw, sh, flip_x=flip_x, flip_y=flip_y)

    def render(self, surface: pygame.Surface, assets: AssetManager, *, ghosts: bool = True) -> None:
        for ghost in self.afterimages if ghosts else ():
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
