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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rl", action="store_true", help="Standalone reinforcement learning policy")
    modes.add_argument("--hybrid", action="store_true", help="Neural-guided planner on stages 1-3")
    parser.add_argument("--rl-dir", type=Path, help="Override bundled policy directory for --rl")
    parser.add_argument("--headless", action="store_true", help="Run headless simulation without window")
    parser.add_argument("--ticks", type=int, default=240, help="Ticks to simulate in --headless mode")
    args = parser.parse_args(argv)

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
            rl_directory=args.rl_dir,
            storage=LocalStorage(persist=False),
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
        rl_directory=args.rl_dir,
        bot_enabled=args.bot,
        neural_bot=args.hybrid,
    )
    app.run_interactive()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
