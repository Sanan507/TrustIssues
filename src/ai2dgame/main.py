"""Main entry point supporting both headless simulation and interactive campaign play."""

from __future__ import annotations

import argparse
from pathlib import Path

from ai2dgame.bots import BotPlayer
from ai2dgame.config import DT, FPS, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.engine import PlayerInput, discover_levels, load_level
from ai2dgame.session import GameSession


def _levels_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "levels"


def _default_level_path() -> Path:
    levels = discover_levels(_levels_dir())
    if levels:
        return levels[0]
    return _levels_dir() / "level_01_intro.json"


def run_headless(level_path: Path, ticks: int = 300) -> dict[str, float | int | bool]:
    """Run a deterministic headless simulation with a BotPlayer."""
    session = GameSession(world=load_level(level_path))
    bot = BotPlayer(noise_prob=0.05)

    for _ in range(ticks):
        if session.world.player.reached_goal:
            break
        session.step(bot.decide(session.world), DT)

    return {
        "level": session.world.level_name,
        "elapsed_time": round(session.world.elapsed_time, 3),
        "attempts": session.world.attempts,
        "deaths": session.world.deaths,
        "reached_goal": session.world.player.reached_goal,
    }


def run_interactive(level_path: Path | None = None) -> None:
    """Launch the interactive 60 FPS Pygame campaign window."""
    import pygame
    from ai2dgame.ui import PygameRenderer, SoundBank

    campaign = [level_path] if level_path is not None else discover_levels(_levels_dir())
    if not campaign:
        campaign = [_default_level_path()]

    level_idx = 0
    session = GameSession(world=load_level(campaign[level_idx]))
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
                        session.load_level_file(campaign[level_idx])
                    elif event.key == pygame.K_r:
                        mods = pygame.key.get_mods()
                        if mods & pygame.KMOD_SHIFT:
                            session.load_level_file(campaign[level_idx])
                        else:
                            session.reset_attempt()

            keys = pygame.key.get_pressed()
            move_dir = int(keys[pygame.K_RIGHT] or keys[pygame.K_d]) - int(
                keys[pygame.K_LEFT] or keys[pygame.K_a]
            )
            jump_held = bool(keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w])
            jump_pressed = jump_held and not prev_jump_held
            prev_jump_held = jump_held

            if session.world.player.reached_goal and not campaign_complete:
                if level_idx + 1 < len(campaign):
                    level_idx += 1
                    session.load_level_file(campaign[level_idx])
                else:
                    campaign_complete = True

            if not campaign_complete:
                events = session.step(
                    PlayerInput(move_dir=move_dir, jump_pressed=jump_pressed, jump_held=jump_held),
                    DT,
                )
                for ev in events:
                    sfx.play(ev.kind)
                renderer.ingest_events(events)

            renderer.draw(
                session.world,
                dt=DT,
                predicted_pos=session.predicted_pos,
                rejected_reasons=session.coordinator.last_rejected_reasons,
                campaign_complete=campaign_complete,
            )
            clock.tick(FPS)
    finally:
        renderer.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="TrustIssues — AI-Powered 2D Ragebait Platformer")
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
