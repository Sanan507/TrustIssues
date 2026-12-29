"""Imitation data generation and independent student evaluation for climbing levels."""

import argparse
import random
from pathlib import Path

import numpy as np

from .ai.imitation import Actor, RadialActor, encode, observe
from .assets import AssetManager
from .audio import AudioManager
from .config import FIXED_DT
from .director import TrapDirector
from .game_state import GameState
from .storage import LocalStorage


def episode(root, level, seed, mode, actor, assets, audio):
    random.seed(seed)
    state = GameState(storage=LocalStorage(persist=False), audio=audio)
    state.set_bot_player_enabled(True)
    state.begin_level(level)
    if actor:
        actor.reset()
    # Independent evaluations attach only the student. No teacher actions or vetoes.
    d = TrapDirector(
        level, state, audio, assets, random.Random(seed), rl_policy=actor if mode == "eval" else None
    )
    result = ["timeout"]
    d.player.on_died.append(result.append)
    if mode != "eval":
        teacher = d.bot_player.compute_controls
        schedule = random.Random(seed + 175)
        remaining = 0 if actor is None else schedule.randint(5, 42)
        chunk = []
        chunks = []

        def record(p, delta, cells, spikes, *args, solids, portal):
            nonlocal remaining, chunk
            obs = observe(p, spikes, solids, portal)
            if remaining:
                remaining -= 1
                if not remaining:
                    d.bot_player.planner.steps.clear()
                return actor.act(obs)
            action = teacher(p, delta, cells, spikes, *args, solids=solids, portal=portal)
            chunk.append(obs + [encode(action)])
            if actor is not None and len(chunk) >= 36:
                chunks.append(chunk)
                chunk = []
                actor.reset()
                remaining = schedule.randint(10, 46)
            return action

        d.bot_player.compute_controls = record
    for tick in range(720):
        d.step(FIXED_DT)
        if d.last_cleared_portal_pos is not None:
            result.append("clear")
            break
        if d.player.is_dead:
            break
    if mode != "eval":
        if result[-1] == "clear":
            chunks.append(chunk)
        for j, part in enumerate(chunks):
            if len(part) < 9:
                continue
            name = f"correction{level}-{seed}-{j}" if actor else f"demo{level}-{seed}"
            tmp = root / f"{name}.partial"
            with tmp.open("wb") as f:
                np.save(f, np.array(part, np.float32))
            tmp.replace(root / f"{name}.npy")
    return result[-1], tick + 1, d.player.position.as_int_tuple()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["teacher", "correct", "eval", "fit"])
    parser.add_argument("--root", type=Path, default=Path("rl_runs/imitation"))
    parser.add_argument("--tag", default="student")
    parser.add_argument("--levels", type=int, nargs="+", default=[4, 6], choices=[4, 6])
    parser.add_argument("--seed", type=int, default=640000000)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--interval", type=int, default=3, choices=range(1, 10))
    parser.add_argument("--epochs", type=int, default=28)
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--parts", type=int, default=1)
    parser.add_argument("--radial", action="store_true")
    parser.add_argument("--gain", type=float, default=1.3)
    parser.add_argument("--memory", type=float, default=1.8)
    a = parser.parse_args()
    if not 0 <= a.part < a.parts or min(a.runs, a.epochs) < 1:
        parser.error("Invalid run settings")
    a.root.mkdir(parents=True, exist_ok=True)
    if a.mode == "fit":
        from .train_imitation import fit

        for level in a.levels:
            if a.radial:
                files = sorted(a.root.glob(f"demo{level}-*.npy")) + sorted(
                    a.root.glob(f"correction{level}-*.npy")
                )
                print(level, len(files), flush=True)
                RadialActor.fit(files, a.root / f"{a.tag}{level}.npz", a.gain, a.memory)
            else:
                fit(a.root, level, a.tag, a.epochs)
        return
    import pygame

    pygame.font.init()
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    for level in a.levels:
        actor = (
            None
            if a.mode == "teacher"
            else (
                RadialActor(a.root / f"{a.tag}{level}.npz")
                if a.radial
                else Actor(a.root / f"{a.tag}{level}.npz", a.interval)
            )
        )
        for k in range(a.part, a.runs, a.parts):
            seed = a.seed + k
            if a.mode == "eval" and (
                any(a.root.glob(f"correction{level}-{seed}-*.npy"))
                or (a.root / f"demo{level}-{seed}.npy").exists()
            ):
                raise ValueError("Evaluation requires fresh seeds")
            print(level, seed, *episode(a.root, level, seed, a.mode, actor, assets, audio), flush=True)


if __name__ == "__main__":
    main()
