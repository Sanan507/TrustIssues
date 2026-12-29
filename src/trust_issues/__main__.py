"""CLI entry point for Trust-Issues (`python -m trust_issues`)."""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from .app import TrustIssuesApp
from .storage import LocalStorage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trust-Issues — 2D Adaptive-Trap Platformer")
    parser.add_argument("--level", type=int, default=None, help="Jump directly to stage 1..6")
    parser.add_argument("--bot", action="store_true", help="Enable autonomous Bot Player")
    parser.add_argument("--no-save", action="store_true", help="Run a demo without writing player progress")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--student", action="store_true", help="Standalone imitation network on stage 4 or 6")
    modes.add_argument("--rl", action="store_true", help="Standalone reinforcement learning policy")
    modes.add_argument("--hybrid", action="store_true", help="Neural-guided planner on stages 1-3")
    parser.add_argument("--rl-dir", type=Path, help="Override bundled policy directory for --rl")
    parser.add_argument("--seed", type=int, help="Run a reproducible RL layout without saving progress")
    parser.add_argument("--headless", action="store_true", help="Run headless simulation without window")
    parser.add_argument("--ticks", type=int, default=240, help="Ticks to simulate in --headless mode")
    args = parser.parse_args(argv)
    if args.student and (args.level not in (4, 6) or args.bot):
        parser.error("Use --student with --level 4 or --level 6 and no --bot")

    if args.seed is not None and not args.rl:
        parser.error("--seed requires --rl")
    if args.rl_dir and not args.rl:
        parser.error("--rl-dir requires --rl")
    if args.headless:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        lvl = args.level if args.level is not None else 1
        app = TrustIssuesApp(
            headless=True,
            start_level=lvl,
            bot_enabled=True,
            neural_bot=args.hybrid,
            rl_bot=args.rl,
            imitation_bot=args.student,
            rl_directory=args.rl_dir,
            storage=LocalStorage(persist=False),
            layout_seed=args.seed,
        )
        res = app.run_headless_sim(ticks=max(1, args.ticks))
        tel = res["telemetry"]
        print(
            f"[headless] level={res['level']} mode={res['mode']} deaths={res['deaths']} "
            f"strategy={tel.get('strategy')} verified={tel.get('path_verified')} "
            f"approved={tel.get('approved')} vetoed={tel.get('vetoed')}"
        )
        return 0

    app = TrustIssuesApp(
        headless=False,
        start_level=(args.level or 1) if args.rl else args.level,
        rl_bot=args.rl,
        imitation_bot=args.student,
        rl_directory=args.rl_dir,
        bot_enabled=args.bot,
        layout_seed=args.seed,
        storage=LocalStorage(persist=False) if args.no_save or args.seed is not None else None,
        neural_bot=args.hybrid,
    )
    if args.seed is not None:
        import pygame

        pygame.display.set_caption(f"Trust Issues | RL demonstration | Fixed layout {args.seed}")
    app.run_interactive()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
