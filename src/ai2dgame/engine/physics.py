"""Deterministic 2D precision platformer physics with Level Devil object lifecycles."""

from __future__ import annotations

import math

from ai2dgame.config import (
    AIR_ACCEL,
    AIR_DECEL,
    CAMERA_SMOOTHING,
    CORNER_CORRECTION_PX,
    COYOTE_TIME_SECONDS,
    FALL_GRAVITY_MULTIPLIER,
    GRAVITY,
    GROUND_ACCEL,
    GROUND_DECEL,
    JUMP_BUFFER_SECONDS,
    JUMP_CUT_MULTIPLIER,
    JUMP_VELOCITY,
    MAX_FALL_SPEED,
    MAX_RUN_SPEED,
    RESPAWN_DELAY_SECONDS,
    SPIKE_HITBOX_INSET_PX,
)
from ai2dgame.engine.models import (
    FloorPhase,
    HazardPhase,
    PlayerInput,
    Rect,
    SpikeState,
    WorldEvent,
    WorldState,
)


def _move_toward(current: float, target: float, max_delta: float) -> float:
    if current < target:
        return min(current + max_delta, target)
    return max(current - max_delta, target)


def _spike_lethal_rect(spike: SpikeState) -> Rect:
    """Return a slightly inset hitbox for spikes so visual edge grazes feel fair."""
    r = spike.rect
    inset_x = min(SPIKE_HITBOX_INSET_PX, max(0.0, (r.width - 4.0) * 0.5))
    inset_y = min(SPIKE_HITBOX_INSET_PX, max(0.0, (r.height - 4.0) * 0.5))
    if spike.direction == "up":
        return Rect(r.x + inset_x, r.y + inset_y, max(4.0, r.width - 2.0 * inset_x), max(4.0, r.height - inset_y))
    if spike.direction == "down":
        return Rect(r.x + inset_x, r.y, max(4.0, r.width - 2.0 * inset_x), max(4.0, r.height - inset_y))
    if spike.direction == "left":
        return Rect(r.x + inset_x, r.y + inset_y, max(4.0, r.width - inset_x), max(4.0, r.height - 2.0 * inset_y))
    return Rect(r.x, r.y + inset_y, max(4.0, r.width - inset_x), max(4.0, r.height - 2.0 * inset_y))


def collect_solid_rects(world: WorldState) -> list[Rect]:
    """Return all currently solid collision rectangles in the world."""
    solids = list(world.static_solids)
    solids.extend(
        f.rect
        for f in world.floors
        if f.phase in (FloorPhase.SOLID, FloorPhase.WARNING) or f.slide_dx != 0.0
    )
    solids.extend(w.rect for w in world.walls)
    solids.extend(p.rect for p in world.platforms)
    solids.extend(s.rect for s in world.stairs if s.extended)
    solids.extend(fb.rect for fb in world.fake_blocks if fb.kind == "hidden" and fb.revealed)
    return solids


def _kill_player(world: WorldState, reason: str) -> None:
    player = world.player
    if not player.alive:
        return
    player.alive = False
    player.death_reason = reason
    player.respawn_timer = RESPAWN_DELAY_SECONDS
    world.deaths += 1
    if world.taunts:
        world.last_taunt = world.taunts[(world.deaths - 1) % len(world.taunts)]
    world.events.append(
        WorldEvent("death", player.rect.center_x, player.rect.center_y, reason)
    )


def _advance_floors(world: WorldState, dt: float) -> None:
    for floor in world.floors:
        if floor.phase == FloorPhase.WARNING:
            floor.telegraph_remaining -= dt
            if floor.telegraph_remaining <= 0.0:
                floor.phase = FloorPhase.OPEN
                floor.telegraph_remaining = 0.0
                floor.open_remaining = floor.recover_seconds
                world.events.append(
                    WorldEvent("slam", floor.rect.center_x, floor.rect.center_y, "floor_open")
                )
        elif floor.phase == FloorPhase.OPEN:
            if floor.slide_dx != 0.0:
                target_x = floor.base_rect.x + floor.slide_dx
                prev_x = floor.rect.x
                floor.rect.x = _move_toward(floor.rect.x, target_x, 320.0 * dt)
                delta = floor.rect.x - prev_x
                player_rect = world.player.rect
                if (
                    delta != 0.0
                    and world.player.on_ground
                    and abs(player_rect.bottom - floor.rect.y) <= 2.5
                    and player_rect.right > prev_x
                    and player_rect.x < prev_x + floor.rect.width
                ):
                    player_rect.x += delta

            floor.open_remaining -= dt
            if floor.open_remaining <= 0.0:
                if floor.slide_dx != 0.0:
                    floor.phase = FloorPhase.RECOVERING
                    floor.open_remaining = 0.0
                elif not floor.base_rect.intersects(world.player.rect, margin=4.0):
                    floor.phase = FloorPhase.SOLID
                    floor.rect.x = floor.base_rect.x
                    floor.rect.y = floor.base_rect.y
                    floor.open_remaining = 0.0
        elif floor.phase == FloorPhase.RECOVERING:
            floor.rect.x = _move_toward(floor.rect.x, floor.base_rect.x, 260.0 * dt)
            if math.isclose(floor.rect.x, floor.base_rect.x, abs_tol=0.5):
                floor.rect.x = floor.base_rect.x
                floor.phase = FloorPhase.SOLID


def _advance_spikes(world: WorldState, dt: float) -> None:
    for spike in world.spikes:
        if spike.phase == HazardPhase.WARNING:
            spike.telegraph_remaining -= dt
            if spike.telegraph_remaining <= 0.0:
                spike.phase = HazardPhase.ACTIVE
                spike.telegraph_remaining = 0.0
                spike.active_remaining = 0.45
        elif spike.phase == HazardPhase.ACTIVE:
            spike.active_remaining -= dt
            if spike.active_remaining <= 0.0:
                spike.phase = HazardPhase.COOLDOWN
                spike.active_remaining = 0.0
                spike.cooldown_remaining = 0.75
        elif spike.phase == HazardPhase.COOLDOWN:
            spike.cooldown_remaining -= dt
            if spike.cooldown_remaining <= 0.0:
                spike.phase = HazardPhase.IDLE
                spike.cooldown_remaining = 0.0


def _advance_walls(world: WorldState, dt: float) -> None:
    for wall in world.walls:
        if wall.phase == HazardPhase.WARNING:
            wall.telegraph_remaining -= dt
            if wall.telegraph_remaining <= 0.0:
                wall.phase = HazardPhase.ACTIVE
                wall.telegraph_remaining = 0.0
        if wall.phase == HazardPhase.ACTIVE:
            goal_x = wall.base_rect.x + wall.target_offset_x
            goal_y = wall.base_rect.y + wall.target_offset_y
            wall.rect.x = _move_toward(wall.rect.x, goal_x, wall.move_speed * dt)
            wall.rect.y = _move_toward(wall.rect.y, goal_y, wall.move_speed * dt)

            # Push or crush player if wall moves into player's rect
            player_rect = world.player.rect
            if world.player.alive and wall.rect.intersects(player_rect):
                dx = goal_x - wall.rect.x
                dy = goal_y - wall.rect.y
                if abs(dx) >= abs(dy) and dx != 0.0:
                    player_rect.x = wall.rect.right if dx > 0 else wall.rect.x - player_rect.width
                elif dy != 0.0:
                    player_rect.y = wall.rect.bottom if dy > 0 else wall.rect.y - player_rect.height

                other_solids = [
                    s for s in collect_solid_rects(world) if s is not wall.rect
                ]
                if any(player_rect.intersects(s) for s in other_solids):
                    _kill_player(world, "crushed_by_wall")

            if math.isclose(wall.rect.x, goal_x, abs_tol=0.5) and math.isclose(
                wall.rect.y, goal_y, abs_tol=0.5
            ):
                wall.rect.x = goal_x
                wall.rect.y = goal_y
                wall.phase = HazardPhase.IDLE
                world.events.append(
                    WorldEvent("slam", wall.rect.center_x, wall.rect.center_y, "wall_slam")
                )


def _advance_stairs_and_door(world: WorldState, dt: float) -> None:
    for stair in world.stairs:
        if stair.pending_extended is not None:
            stair.telegraph_remaining -= dt
            if stair.telegraph_remaining <= 0.0:
                stair.extended = stair.pending_extended
                stair.pending_extended = None
                stair.telegraph_remaining = 0.0

    door = world.goal
    if door.pending_anchor_idx is not None:
        door.telegraph_remaining -= dt
        if door.telegraph_remaining <= 0.0:
            idx = door.pending_anchor_idx
            door.pending_anchor_idx = None
            door.telegraph_remaining = 0.0
            if 0 <= idx < len(door.alt_anchors):
                ax, ay = door.alt_anchors[idx]
                door.rect.x = ax
                door.rect.y = ay
                door.active_anchor_idx = idx
                door.relocated = True
                world.events.append(
                    WorldEvent("door_bait", door.rect.center_x, door.rect.center_y, "door_moved")
                )


def _move_platforms_and_saws(world: WorldState, dt: float) -> None:
    for plat in world.platforms:
        dx = plat.vx * dt
        next_x = plat.rect.x + dx
        if next_x < plat.min_x:
            next_x = plat.min_x
            plat.vx = abs(plat.vx)
        elif next_x + plat.rect.width > plat.max_x:
            next_x = plat.max_x - plat.rect.width
            plat.vx = -abs(plat.vx)

        delta_applied = next_x - plat.rect.x
        plat.rect.x = next_x

        player_rect = world.player.rect
        on_top = (
            world.player.on_ground
            and abs(player_rect.bottom - plat.rect.y) <= 2.5
            and player_rect.right > plat.rect.x
            and player_rect.x < plat.rect.right
        )
        if on_top:
            player_rect.x += delta_applied

    for saw in world.saws:
        seg_dx = saw.end_x - saw.start_x
        seg_dy = saw.end_y - saw.start_y
        seg_len = math.hypot(seg_dx, seg_dy)
        if seg_len > 1e-3:
            saw.progress += saw.direction * (saw.speed * dt) / seg_len
            if saw.progress >= 1.0:
                saw.progress = 1.0
                saw.direction = -1
            elif saw.progress <= 0.0:
                saw.progress = 0.0
                saw.direction = 1
            saw.x = saw.start_x + seg_dx * saw.progress
            saw.y = saw.start_y + seg_dy * saw.progress
        saw.angle_deg = (saw.angle_deg + 360.0 * dt) % 360.0


def step_world(world: WorldState, player_input: PlayerInput, dt: float) -> None:
    """Advance world simulation by dt seconds."""
    world.events.clear()
    player = world.player

    if not player.alive:
        player.respawn_timer -= dt
        if player.respawn_timer <= 0.0:
            reset_player_to_spawn(world)
        return

    if player.reached_goal:
        return

    world.elapsed_time += dt
    _advance_floors(world, dt)
    _advance_spikes(world, dt)
    _advance_walls(world, dt)
    _advance_stairs_and_door(world, dt)
    _move_platforms_and_saws(world, dt)

    if not player.alive:
        return

    # Recover squash/stretch toward neutral (1.0, 1.0)
    player.squash_x = _move_toward(player.squash_x, 1.0, 4.5 * dt)
    player.squash_y = _move_toward(player.squash_y, 1.0, 4.5 * dt)

    # Coyote time and jump buffer timers
    if player.on_ground:
        player.coyote_timer = COYOTE_TIME_SECONDS
    else:
        player.coyote_timer = max(0.0, player.coyote_timer - dt)

    if player_input.jump_pressed:
        player.jump_buffer_timer = JUMP_BUFFER_SECONDS
    else:
        player.jump_buffer_timer = max(0.0, player.jump_buffer_timer - dt)

    # Smooth horizontal acceleration/deceleration
    if player_input.move_dir != 0:
        player.facing = 1 if player_input.move_dir > 0 else -1
        accel = GROUND_ACCEL if player.on_ground else AIR_ACCEL
        player.vx = _move_toward(player.vx, player_input.move_dir * MAX_RUN_SPEED, accel * dt)
    else:
        decel = GROUND_DECEL if player.on_ground else AIR_DECEL
        player.vx = _move_toward(player.vx, 0.0, decel * dt)

    # Execute jump if buffered and within coyote time
    if player.jump_buffer_timer > 0.0 and player.coyote_timer > 0.0:
        player.vy = JUMP_VELOCITY
        player.on_ground = False
        player.coyote_timer = 0.0
        player.jump_buffer_timer = 0.0
        player.squash_x = 0.78
        player.squash_y = 1.25
        world.events.append(WorldEvent("jump", player.rect.center_x, player.rect.bottom))

    # Variable jump height cut when releasing jump key early
    if not player_input.jump_held and player.vy < -120.0:
        player.vy *= JUMP_CUT_MULTIPLIER

    # Gravity (slightly snappier fall)
    grav = GRAVITY * (FALL_GRAVITY_MULTIPLIER if player.vy > 0.0 else 1.0)
    player.vy = min(player.vy + grav * dt, MAX_FALL_SPEED)

    solids = collect_solid_rects(world)

    # Horizontal sweep
    player.rect.x += player.vx * dt
    player.rect.x = max(0.0, min(player.rect.x, world.width - player.rect.width))
    for solid in solids:
        if player.rect.intersects(solid):
            if player.vx > 0:
                player.rect.x = solid.x - player.rect.width
            elif player.vx < 0:
                player.rect.x = solid.right
            player.vx = 0.0

    # Vertical sweep with upward corner-correction
    player.was_on_ground = player.on_ground
    player.rect.y += player.vy * dt
    player.on_ground = False
    for solid in solids:
        if player.rect.intersects(solid):
            if player.vy > 0:
                player.rect.y = solid.y - player.rect.height
                if not player.was_on_ground and player.vy > 220.0:
                    player.squash_x = 1.22
                    player.squash_y = 0.8
                    world.events.append(WorldEvent("land", player.rect.center_x, player.rect.bottom))
                player.vy = 0.0
                player.on_ground = True
            elif player.vy < 0:
                # Corner-correction: nudge around small ceiling edge clips
                left_overlap = player.rect.right - solid.x
                right_overlap = solid.right - player.rect.x
                nudged = False
                if 0.0 < left_overlap <= CORNER_CORRECTION_PX:
                    candidate = Rect(
                        solid.x - player.rect.width,
                        player.rect.y,
                        player.rect.width,
                        player.rect.height,
                    )
                    if candidate.x >= 0.0 and not any(
                        candidate.intersects(s) for s in solids if s is not solid
                    ):
                        player.rect.x = candidate.x
                        nudged = True
                elif 0.0 < right_overlap <= CORNER_CORRECTION_PX:
                    candidate = Rect(
                        solid.right,
                        player.rect.y,
                        player.rect.width,
                        player.rect.height,
                    )
                    if candidate.right <= world.width and not any(
                        candidate.intersects(s) for s in solids if s is not solid
                    ):
                        player.rect.x = candidate.x
                        nudged = True
                if not nudged:
                    player.rect.y = solid.bottom
                    player.vy = 0.0

    # Fake / troll blocks interaction
    for fb in world.fake_blocks:
        if not fb.revealed and player.rect.intersects(fb.rect):
            if fb.kind == "hidden" and player.vy < 0:
                fb.revealed = True
                player.rect.y = fb.rect.bottom
                player.vy = 0.0
                world.events.append(WorldEvent("slam", fb.rect.center_x, fb.rect.center_y, "hidden_block"))
            elif fb.kind == "passable":
                fb.revealed = True
                world.events.append(WorldEvent("telegraph", fb.rect.center_x, fb.rect.center_y, "fake_block"))

    if player.on_ground and abs(player.vx) > 20.0:
        player.run_cycle += abs(player.vx) * dt * 0.08
    else:
        player.run_cycle = 0.0

    # Checkpoints
    for cp in world.checkpoints:
        if not cp.activated and player.rect.intersects(cp.rect):
            cp.activated = True
            world.active_spawn = (cp.rect.x, cp.rect.bottom - player.rect.height)
            world.events.append(WorldEvent("checkpoint", cp.rect.center_x, cp.rect.center_y))

    # Fall out of bounds
    if player.rect.y > world.height + 64:
        _kill_player(world, "fell_into_pit")
        return

    # Active spike collision (with forgiving inset hitbox)
    for spike in world.spikes:
        if spike.phase == HazardPhase.ACTIVE and player.rect.intersects(_spike_lethal_rect(spike)):
            _kill_player(world, "impaled_by_spike")
            return

    # Sawblade collision
    for saw in world.saws:
        if player.rect.circle_intersects(saw.x, saw.y, saw.radius * 0.82):
            _kill_player(world, "sliced_by_sawblade")
            return

    # Goal reached
    if player.rect.intersects(world.goal.rect):
        player.reached_goal = True
        world.events.append(WorldEvent("goal", world.goal.rect.center_x, world.goal.rect.center_y))

    world.camera.follow(
        player.rect.center_x,
        player.rect.center_y,
        world.width,
        world.height,
        dt,
        smoothing=CAMERA_SMOOTHING,
    )


def reset_player_to_spawn(world: WorldState) -> None:
    """Respawn player at active checkpoint and restore transient level traps."""
    world.player.rect.x, world.player.rect.y = world.active_spawn
    world.player.vx = 0.0
    world.player.vy = 0.0
    world.player.on_ground = False
    world.player.was_on_ground = False
    world.player.coyote_timer = 0.0
    world.player.jump_buffer_timer = 0.0
    world.player.squash_x = 1.0
    world.player.squash_y = 1.0
    world.player.alive = True
    world.player.death_reason = ""
    world.player.respawn_timer = 0.0
    world.player.reached_goal = False
    world.attempts += 1

    # Restore collapsible floors and resetting walls so attempts stay fair
    for floor in world.floors:
        floor.phase = FloorPhase.SOLID
        floor.rect.x = floor.base_rect.x
        floor.rect.y = floor.base_rect.y
        floor.telegraph_remaining = 0.0
        floor.open_remaining = 0.0

    for wall in world.walls:
        wall.phase = HazardPhase.IDLE
        wall.rect.x = wall.base_rect.x
        wall.rect.y = wall.base_rect.y
        wall.target_offset_x = 0.0
        wall.target_offset_y = 0.0
        wall.telegraph_remaining = 0.0

    for spike in world.spikes:
        spike.phase = HazardPhase.IDLE
        spike.telegraph_remaining = 0.0
        spike.active_remaining = 0.0
        spike.cooldown_remaining = 0.0

    for fb in world.fake_blocks:
        fb.revealed = False

    world.camera.snap(
        world.player.rect.center_x,
        world.player.rect.center_y,
        world.width,
        world.height,
    )
