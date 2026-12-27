"""Resumable planner-free policy search. Compare challengers on identical layouts."""

import argparse
import json
import random
from pathlib import Path

from .ai.rl_policy import MODEL_DIR, RLPolicy
from .train_rl import initial, mutate, rollout

TRAIN = 82000
SIZE = 10
TARGET = 9


def rank(scores):
    return sum(win for _, _, win in scores), sum(r for r, _, _ in scores)


def episode(level, seed, weights, cache):
    # Fixed seed + identical decisions reproduce every state by induction.
    # A single divergence requires a full simulation, including trap reactions.
    policy = RLPolicy(weights)
    history = cache.setdefault((level, seed), [])
    for trace, result in history:
        if all(policy.decide(*inputs) == action for inputs, action in trace):
            return result
    trace = []
    result = rollout(level, seed, weights, training=False, trace=trace)
    history.insert(0, (trace, result))
    del history[4:]
    return result


def challenge(level, weights, previous, cache, seed=TRAIN):
    # Try failures first. Stop only when the candidate cannot tie the clear count.
    order = sorted(range(SIZE), key=lambda i: previous[i][2]) if previous else range(SIZE)
    needed = rank(previous)[0]
    scores = [None] * SIZE
    for count, index in enumerate(order, 1):
        scores[index] = episode(level, seed + index, weights, cache)
        needed -= scores[index][2]
        if needed > SIZE - count:
            return None
    return scores


def child(weights, rng):
    if len(weights) == 3 and rng.random() < 0.65:
        # Change a subset of the landing-conditioned logits without disturbing other heights.
        memory = [row.copy() for row in weights[2]]
        for row in rng.sample(memory, rng.randint(1, 6)):
            row[rng.randrange(len(row))] += rng.gauss(0, 2.5)
        return [*weights[:2], memory]
    if len(weights) == 2 and rng.random() < 0.12:
        return initial(rng)
    return mutate(weights, rng)


def write(path, record):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record))
    tmp.replace(path)


def search(level, directory, warm, batch, cache):
    path = directory / f"stage{level}.json"
    if path.exists():
        record = json.loads(path.read_text())
        if record["level"] != level or "scores" not in record:
            raise ValueError(f"Invalid training state in {path}")
        if record.get("checked") == record["weights"]:
            # Refresh the training set after poor transfer, keeping evaluation seeds separate.
            record["seed"] -= SIZE
            record["scores"] = challenge(level, record["weights"], [], cache, record["seed"])
            cache.clear()
            write(path, record)
    else:
        w = RLPolicy.load(level).weights
        record = dict(level=level, trial=0, seed=TRAIN, weights=w, scores=challenge(level, w, [], cache))
        write(path, record)
    print(level, "starting", record["trial"], rank(record["scores"]), flush=True)
    for _ in range(batch):
        trial = record["trial"] + 1
        rng = random.Random(100 * trial + level)
        if trial == 1 and warm:
            w = RLPolicy.load(level, warm).weights
        else:
            w = child(record["weights"], rng)
        scores = challenge(level, w, record["scores"], cache, record["seed"])
        record["trial"] = trial
        if scores and rank(scores) > rank(record["scores"]):
            record.update(weights=w, scores=scores)
            print(level, "improved", trial, rank(scores), flush=True)
        write(path, record)
        if rank(record["scores"])[0] >= TARGET and record.get("checked") != record["weights"]:
            break
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("rl_runs/search"))
    parser.add_argument("--warm-start", type=Path)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--until-target", action="store_true", help="Keep going until every stage passes")
    args = parser.parse_args()
    root = args.output
    if root.resolve() == MODEL_DIR.resolve() or min(args.batch, args.rounds) < 1:
        parser.error("Use a separate output directory and positive counts")
    root.mkdir(exist_ok=True, parents=True)
    status = root / "progress.json"
    state = json.loads(status.read_text()) if status.exists() else dict(next_seed=200000, passed={})
    if state.get("complete"):
        return
    cache = {}
    rounds = 0
    while args.until_target or rounds < args.rounds:
        rounds += 1
        for level in (5, 1, 4, 2, 6, 3):
            key = str(level)
            if key in state["passed"] and (root / f"stage{level}.json").exists():
                continue
            record = search(level, root, args.warm_start, args.batch, cache)
            if rank(record["scores"])[0] < TARGET or record.get("checked") == record["weights"]:
                continue
            seed = state["next_seed"]
            state["next_seed"] += 20
            write(status, state)
            wins = sum(
                rollout(level, s, record["weights"], training=False)[2] for s in range(seed, seed + 20)
            )
            print(level, "validation", seed, wins, "/20", flush=True)
            record["checked"] = record["weights"]
            write(root / f"stage{level}.json", record)
            if wins >= 18:
                state["passed"][key] = [seed, wins]
                write(status, state)
        if len(state["passed"]) == 6:
            seed = state["next_seed"]
            state["next_seed"] += 100
            write(status, state)
            final = {}
            for level in range(1, 7):
                w = RLPolicy.load(level, root).weights
                wins = sum(rollout(level, s, w, training=False)[2] for s in range(seed, seed + 100))
                print(level, "test", seed, wins, "/100", flush=True)
                final[str(level)] = wins
                if wins < 90:
                    del state["passed"][str(level)]
            state["test"] = dict(seed=seed, wins=final)
            state["complete"] = min(final.values()) >= 90
            write(status, state)
            if state["complete"]:
                return


if __name__ == "__main__":
    main()
