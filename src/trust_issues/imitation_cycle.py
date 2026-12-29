"""Bounded, offline student training. One worker per stage."""

import argparse
import json
import random
import secrets
import time
from collections import Counter
from pathlib import Path

from .imitate import AssetManager, AudioManager, RadialActor, episode


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(path)


def run(root, level, minutes):
    import pygame

    pygame.font.init()
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    deadline = time.monotonic() + minutes * 60
    progress = root / f"progress{level}.json"
    record = (
        json.loads(progress.read_text()) if progress.exists() else dict(level=level, rounds=[], best=None)
    )

    def attempt(seed, mode, actor):
        outcome, ticks, _ = episode(root, level, seed, mode, actor, assets, audio)
        return [seed, outcome, ticks]

    def report(info):
        save(progress, record)
        print(level, info, flush=True)

    def check(name, stage, actor, key):
        results = stage[key]
        for seed in stage[key + "_seeds"][len(results) :]:
            if time.monotonic() >= deadline:
                return False
            results.append(attempt(seed, "eval", actor))
            if len(results) % 5 == 0:
                report([name, key, len(results), dict(Counter(r[1] for r in results))])
        return True

    def score(rows):
        return sum(r[1] == "clear" for r in rows)

    while time.monotonic() < deadline:
        if record.get("passed"):
            return
        if not record["rounds"] or record["rounds"][-1].get("complete"):
            number = len(record["rounds"])
            tag = "r1" if number == 0 else f"round{number}_"
            rng = random.Random(secrets.randbits(64))
            # Disjoint bands for training, checkpoint selection and independent testing.
            stage = dict(
                tag=tag,
                validation=[],
                test=[],
                validation_seeds=rng.sample(range(710000000, 720000000), 24),
                test_seeds=rng.sample(range(810000000, 890000000), 100),
                training=[],
            )
            record["rounds"].append(stage)
            save(progress, record)
        stage = record["rounds"][-1]
        number = len(record["rounds"]) - 1
        name = stage["tag"]
        model = root / f"{name}{level}.npz"
        if number and not model.exists():
            parent = RadialActor(root / f"{record['best']}{level}.npz")
            for k in range(len(stage["training"]), 120):
                if time.monotonic() >= deadline:
                    return
                seed = 630000000 + number * 10000 + k
                mode = "teacher" if k % 3 else "correct"
                stage["training"].append(attempt(seed, mode, parent if mode == "correct" else None))
                if len(stage["training"]) % 10 == 0:
                    report([name, "data", len(stage["training"])])
            files = sorted(root.glob(f"demo{level}-*.npy")) + sorted(root.glob(f"correction{level}-*.npy"))
            gain, memory = [(1.3, 1.8), (1.1, 3.2), (1.7, 2.5), (1.0, 0.7)][(number - 1) % 4]
            RadialActor.fit(files, model, gain, memory)
            stage.update(files=len(files), gain=gain, memory=memory)
            report([name, "fit", len(files)])
        student = RadialActor(model)
        if not check(name, stage, student, "validation"):
            return
        if number:
            incumbent = RadialActor(root / f"{record['best']}{level}.npz")
            stage.setdefault("reference", [])
            stage["reference_seeds"] = stage["validation_seeds"]
            if not check(name, stage, incumbent, "reference"):
                return
        if not number or score(stage["validation"]) > score(stage["reference"]):
            record["best"] = name
        # An incomplete or small comparison never counts as passing.
        if not number or (record["best"] == name and score(stage["validation"]) >= 20):
            if not check(name, stage, student, "test"):
                return
            stage["clears"] = score(stage["test"])
            record["passed"] = stage["clears"] >= 90
        stage["complete"] = True
        report([name, "complete", record["best"], stage.get("clears")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--level", type=int, required=True, choices=[4, 6])
    parser.add_argument("--minutes", type=int, default=100)
    parser.add_argument("--root", type=Path, default=Path("rl_runs/imitation"))
    args = parser.parse_args()
    run(args.root, args.level, args.minutes)
