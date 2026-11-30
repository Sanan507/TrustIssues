"""Main entry point supporting both headless simulation and interactive campaign play."""

from __future__ import annotations

import argparse
from pathlib import Path

from ai2dgame.agents import (
    GeneticWallAgent,
    KalmanFuzzyPlatformAgent,
    MCTSStairAgent,
    ThompsonSamplingSpikeAgent,
    WallGene,
)
from ai2dgame.bots import BotPlayer
from ai2dgame.config import DT, FPS, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.coordinator import FairnessCoordinator
from ai2dgame.engine import (
    PlayerInput,
    discover_levels,
    load_level,
    reset_player_to_spawn,
    step_world,
)


def _levels_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "levels"


def _default_level_path() -> Path:
    levels = discover_levels(_levels_dir())
    if levels:
        return levels[0]
    return _levels_dir() / "level_01_intro.json"


def _build_agents():
    wall_agent = GeneticWallAgent(
        genome=[
            WallGene(wall_id="wall_slam_1", trigger_distance_x=95.0, offset_x=0.0, offset_y=85.0),
            WallGene(wall_id="wall_slam_2", trigger_distance_x=95.0, offset_x=0.0, offset_y=80.0),
        ]
    )
    spike_agent = ThompsonSamplingSpikeAgent()
    platform_agent = KalmanFuzzyPlatformAgent()
    stair_agent = MCTSStairAgent()
    return wall_agent, spike_agent, platform_agent, stair_agent


def run_headless(level_path: Path, ticks: int = 300) -> dict[str, float | int | bool]:
    """Run a deterministic headless simulation with a BotPlayer."""
    world = load_level(level_path)
    agents = _build_agents()
    coordinator = FairnessCoordinator()
    bot = BotPlayer(noise_prob=0.05)

    for _ in range(ticks):
        if world.player.reached_goal:
            break

        if world.player.alive:
            proposals = []
            for agent in agents:
                proposals.extend(agent.propose(world, DT))
            coordinator.arbitrate_and_apply(world, proposals)

        bot_input = bot.decide(world)
        step_world(world, bot_input, DT)

    return {
        "level": world.level_name,
        "elapsed_time": round(world.elapsed_time, 3),
        "attempts": world.attempts,
        "deaths": world.deaths,
        "reached_goal": world.player.reached_goal,
    }


def run_interactive(level_path: Path | None = None) -> None:
    """Launch the interactive 60 FPS Pygame campaign window."""
    import pygame
    from ai2dgame.ui import PygameRenderer, SoundBank

    campaign = [level_path] if level_path is not None else discover_levels(_levels_dir())
    if not campaign:
        campaign = [_default_level_path()]

    level_idx = 0
    world = load_level(campaign[level_idx])
    wall_agent, spike_agent, platform_agent, stair_agent = _build_agents()
    agents = (wall_agent, spike_agent, platform_agent, stair_agent)
    coordinator = FairnessCoordinator()
    renderer = PygameRenderer(SCREEN_WIDTH, SCREEN_HEIGHT)
    sfx = SoundBank(enabled=True)
    clock = pygame.time.Clock()
    running = True
    prev_jump_held = False
    campaign_complete = False

    try:
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_F1:
                        renderer.toggle_debug()
                    elif event.key == pygame.K_RETURN and campaign_complete:
                        level_idx = 0
                        campaign_complete = False
                        world = load_level(campaign[level_idx])
                        platform_agent.tracker.reset()
                    elif event.key == pygame.K_r:
                        mods = pygame.key.get_mods()
                        if mods & pygame.KMOD_SHIFT:
                            world = load_level(campaign[level_idx])
                            platform_agent.tracker.reset()
                        else:
                            reset_player_to_spawn(world)

            keys = pygame.key.get_pressed()
            move_dir = int(keys[pygame.K_RIGHT] or keys[pygame.K_d]) - int(
                keys[pygame.K_LEFT] or keys[pygame.K_a]
            )
            jump_held = bool(keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w])
            jump_pressed = jump_held and not prev_jump_held
            prev_jump_held = jump_held

            if world.player.reached_goal and not campaign_complete:
                if level_idx + 1 < len(campaign):
                    level_idx += 1
                    world = load_level(campaign[level_idx])
                    platform_agent.tracker.reset()
                else:
                    campaign_complete = True

            if not campaign_complete:
                if world.player.alive:
                    proposals = []
                    for agent in agents:
                        proposals.extend(agent.propose(world, DT))
                    coordinator.arbitrate_and_apply(world, proposals)

                step_world(
                    world,
                    PlayerInput(move_dir=move_dir, jump_pressed=jump_pressed, jump_held=jump_held),
                    DT,
                )

                for ev in world.events:
                    sfx.play(ev.kind)
                renderer.ingest_events(world.events)

            renderer.draw(
                world,
                dt=DT,
                predicted_pos=platform_agent.last_prediction,
                rejected_reasons=coordinator.last_rejected_reasons,
                campaign_complete=campaign_complete,
            )
            clock.tick(FPS)
    finally:
        renderer.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Powered 2D Ragebait Platformer")
    parser.add_argument("--headless", action="store_true", help="Run bot smoke simulation without UI")
    parser.add_argument("--level", type=Path, default=None, help="Optional single level JSON path")
    args = parser.parse_args()

    if args.headless:
        target = args.level if args.level is not None else _default_level_path()
        summary = run_headless(target)
        print(f"Headless simulation complete: {summary}")
    else:
        run_interactive(args.level)


if __name__ == "__main__":
    main()
