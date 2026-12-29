"""Parallel, full-spawn evolutionary fine-tuning for the two climbing stages."""

import argparse
import json
import random
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

from .league import child, write
from .train_rl import rollout


def read(path):
    return json.loads(path.read_text())


def policy(record):
    return dict(weights=record["weights"], controls=record.get("controls", {}))


def candidate(parent, rng):
    """Explore coherent changes that persist across an entire attempt."""
    result = deepcopy(parent)
    controls = result["controls"]
    kind = rng.randrange(5)
    if kind == 0:
        controls["ground_period"] = rng.choice([4, 5, 6, 7, 8, 9, 10])
    elif kind == 1:
        result["weights"] = child(result["weights"], rng)
    else:
        # Modify action preferences at one landing height without erasing other skills.
        row = rng.choice(result["weights"][2][6:16:1] + result["weights"][2][15:16] * 4)
        scale = rng.choice([0.6, 1.5, 3.0])
        for i in rng.sample([0, 1, 3, 4, 5, 6], 3):
            row[i] += rng.gauss(0, scale)
    return result


def score(level, seed, policies):
    # Evaluate siblings together so the physics checker's exact cache stays warm.
    scores = []
    for p in policies:
        reward, ticks, clear = rollout(level, seed, **p, training=False)
        # LandingReward measures sustained support. Ignore horizontal wandering
        # within the same tier. Time matters only for successful runs.
        tier = int((reward + 80) // 340) if not clear else 0
        scores.append((int(clear), tier, -ticks if clear else 0))
    return scores


def compare(pool, level, start, count, policies):
    jobs = [pool.submit(score, level, seed, policies) for seed in range(start, start + count)]
    rows = [job.result() for job in jobs]
    return [tuple(map(sum, zip(*column))) for column in zip(*rows)]


def setup(source, root):
    if source.resolve() == root.resolve():
        raise ValueError("Keep the original run separate")
    status = root / "progress.json"
    if status.exists():
        state = read(status)
        if state.get("algorithm") != "climb_search":
            raise ValueError("Choose a new training folder")
        return state
    if root.exists() and any(root.iterdir()):
        raise ValueError("Expected an empty folder")
    root.mkdir(parents=True, exist_ok=True)
    (root / "working").mkdir()
    initial = read(source / "progress.json")
    if not all(str(i) in initial["passed"] for i in (1, 2, 3, 5)):
        raise ValueError("Other stages must have passed validation")
    for level in range(1, 7):
        name = f"stage{level}.json"
        record = read(source / "best" / name)
        if record["level"] != level:
            raise ValueError("Wrong stage checkpoint")
        write(root / name, record)
        if level in (4, 6):
            write(root / "working" / name, policy(record))
    state = dict(algorithm="climb_search", trial=0, passed=initial["passed"], validation={})
    write(status, state)
    return state


def search(pool, source, root, state, level):
    name = f"stage{level}.json"
    key = str(level)
    trial = state["trial"]
    working = root / "working" / name
    current = read(working)
    rng = random.Random(100 * trial + level)
    options = [current]
    if trial == 1:
        options.append(policy(read(source / name)))
        options.append(dict(weights=current["weights"], controls=dict(ground_period=6)))
        if level == 4:
            other = policy(read(source / "best" / "stage6.json"))
            other["controls"] = dict(mirror=True)
            options.append(other)
    while len(options) < 4:
        options.append(candidate(current, rng))
    seed = 12000000 + trial * 1000 + level * 100
    scores = compare(pool, level, seed, 4, options)
    winner = max(range(len(options)), key=scores.__getitem__)
    print(level, "trial", trial, "training", scores, "selected", winner, flush=True)
    write(working, options[winner])
    if trial != 1 and trial % 4 and scores[winner][0] < 3:
        return
    saved = policy(read(root / name))
    challenger = options[winner]
    pair = [saved] if saved == challenger else [saved, challenger]
    start = seed + 20
    results = compare(pool, level, start, 20, pair)
    # Keep the demo checkpoint unless the challenger wins more full games.
    promote = results[-1][0] > results[0][0]
    wins = results[int(promote)][0]
    if promote:
        write(root / name, dict(level=level, algorithm="climb_search", trial=trial, seed=seed, **challenger))
    elif results[-1][0] < results[0][0]:
        write(working, saved)
    state["validation"][key] = dict(seed=start, wins=wins, trial=trial)
    if wins >= 18:
        state["passed"][key] = wins
    print(level, "validation", start, results, "promoted", promote, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("rl_runs/curriculum"))
    parser.add_argument("--output", type=Path, default=Path("rl_runs/climb_demo"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=0, help="Zero runs until qualification")
    args = parser.parse_args()
    root = args.output
    state = setup(args.source, root)
    end = state["trial"] + args.rounds
    with ProcessPoolExecutor(args.workers) as pool:
        while not state.get("complete") and (not args.rounds or state["trial"] < end):
            state["trial"] += 1
            for level in (4, 6):
                if str(level) not in state["passed"]:
                    search(pool, args.source, root, state, level)
                    write(root / "progress.json", state)
            if len(state["passed"]) == 6:
                start = 12000000 + state["trial"] * 1000 + 800
                scores = {}
                for level in range(1, 7):
                    p = policy(read(root / f"stage{level}.json"))
                    scores[str(level)] = compare(pool, level, start, 100, [p])[0][0]
                    print(level, "final", start, scores[str(level)], flush=True)
                state.update(test=dict(seed=start, wins=scores), complete=min(scores.values()) >= 90)
                for level in ("4", "6"):
                    if scores[level] < 90:
                        del state["passed"][level]
                write(root / "progress.json", state)
                if len(state["passed"]) == 6 and not state["complete"]:
                    print("Other stages need retraining. See progress.json", flush=True)
                    break


if __name__ == "__main__":
    main()
