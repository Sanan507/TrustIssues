"""Main entry point supporting headless simulation and full interactive UI campaign."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TypedDict

from ai2dgame.bots import BotPlayer
from ai2dgame.config import DT, FPS, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.engine import PlayerInput, discover_levels, load_level
from ai2dgame.session import GameSession
from ai2dgame.ui import GameFlowController, LevelCardMeta, PygameRenderer, ScreenMode, SoundBank


class HeadlessSummary(TypedDict):
    """Structured summary returned by run_headless."""

    level: str
    elapsed_time: float
    attempts: int
    deaths: int
    reached_goal: bool


def _levels_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "levels"


def _default_level_path() -> Path:
    levels = discover_levels(_levels_dir())
    if levels:
        return levels[0]
    return _levels_dir() / "level_01_intro.json"


def _load_level_cards(paths: list[Path]) -> list[LevelCardMeta]:
    cards: list[LevelCardMeta] = []
    for path in paths:
        raw = json.loads(path.read_text(encoding="utf-8"))
        cards.append(
            LevelCardMeta(
                path=path,
                name=str(raw.get("name", path.stem)),
                subtitle=str(raw.get("subtitle", "")),
                theme=str(raw.get("theme", "amber_crypt")),
            )
        )
    return cards


def run_headless(level_path: Path, ticks: int = 300) -> HeadlessSummary:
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
    """Launch the interactive 60 FPS Pygame window with title, level select, pause, and victory screens."""
    import pygame

    campaign = [level_path] if level_path is not None else discover_levels(_levels_dir())
    if not campaign:
        campaign = [_default_level_path()]

    cards = _load_level_cards(campaign)
    flow = GameFlowController(levels=campaign)
    if level_path is not None:
        flow.start_from_title()

    session = GameSession(world=load_level(campaign[flow.active_index]))
    renderer = PygameRenderer(SCREEN_WIDTH, SCREEN_HEIGHT)
    sfx = SoundBank(enabled=True)
    clock = pygame.time.Clock()
    running = True
    prev_jump_held = False

    def _load_index(idx: int) -> None:
        session.load_level_file(campaign[idx])
        renderer.reset_visuals()

    try:
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_F1:
                        renderer.toggle_debug()
                    elif flow.mode == ScreenMode.TITLE:
                        if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                            idx = flow.start_from_title()
                            _load_index(idx)
                        elif event.key == pygame.K_l:
                            flow.open_level_select()
                        elif event.key == pygame.K_q:
                            running = False
                    elif flow.mode == ScreenMode.LEVEL_SELECT:
                        if event.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_DOWN, pygame.K_s):
                            flow.move_selection(1)
                        elif event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_UP, pygame.K_w):
                            flow.move_selection(-1)
                        elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                            idx = flow.select_current_level()
                            _load_index(idx)
                        elif event.key == pygame.K_ESCAPE:
                            flow.return_to_title()
                    elif flow.mode == ScreenMode.PLAYING:
                        if event.key == pygame.K_ESCAPE:
                            flow.toggle_pause()
                        elif event.key == pygame.K_F5:
                            _load_index(flow.active_index)
                        elif event.key == pygame.K_r:
                            mods = pygame.key.get_mods()
                            if mods & pygame.KMOD_SHIFT:
                                _load_index(flow.active_index)
                            else:
                                session.reset_attempt()
                                renderer.reset_visuals()
                    elif flow.mode == ScreenMode.PAUSED:
                        if event.key == pygame.K_ESCAPE:
                            flow.toggle_pause()
                        elif event.key == pygame.K_r:
                            _load_index(flow.active_index)
                            flow.mode = ScreenMode.PLAYING
                        elif event.key == pygame.K_l:
                            flow.open_level_select()
                        elif event.key == pygame.K_t:
                            flow.return_to_title()
                    elif flow.mode == ScreenMode.LEVEL_CLEAR:
                        if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                            next_idx = flow.advance_next_level()
                            if next_idx is not None:
                                _load_index(next_idx)
                        elif event.key == pygame.K_r:
                            _load_index(flow.active_index)
                            flow.mode = ScreenMode.PLAYING
                        elif event.key == pygame.K_l:
                            flow.open_level_select()
                    elif flow.mode == ScreenMode.VICTORY:
                        if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                            idx = flow.restart_campaign()
                            _load_index(idx)
                        elif event.key == pygame.K_l:
                            flow.open_level_select()
                        elif event.key == pygame.K_ESCAPE:
                            flow.return_to_title()

            keys = pygame.key.get_pressed()
            move_dir = int(keys[pygame.K_RIGHT] or keys[pygame.K_d]) - int(
                keys[pygame.K_LEFT] or keys[pygame.K_a]
            )
            jump_held = bool(keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w])
            jump_pressed = jump_held and not prev_jump_held
            prev_jump_held = jump_held

            if flow.mode == ScreenMode.PLAYING:
                events = session.step(
                    PlayerInput(move_dir=move_dir, jump_pressed=jump_pressed, jump_held=jump_held),
                    DT,
                )
                for ev in events:
                    sfx.play(ev.kind)
                renderer.ingest_events(events)

                if session.world.player.reached_goal:
                    flow.on_level_cleared(session.world.elapsed_time, session.world.deaths)

            renderer.draw(
                session.world,
                dt=DT,
                predicted_pos=session.predicted_pos,
                rejected_reasons=session.coordinator.last_rejected_reasons,
                flow=flow,
                level_cards=cards,
            )
            clock.tick(FPS)
    finally:
        renderer.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="TrustIssues: AI-Powered 2D Ragebait Platformer")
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
