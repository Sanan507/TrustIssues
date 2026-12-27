"""Resumable planner-free policy search. Compare challengers on identical layouts."""

import argparse
import json
import random
from pathlib import Path

from .ai.rl_policy import MODEL_DIR, RLPolicy
from .ai.vision import expand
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


def challenge(level, weights, previous, cache, seed=TRAIN, seeds=None):
    seeds = list(range(seed, seed + SIZE)) if seeds is None else seeds
    size = len(seeds)
    # Try failures first. Stop only when the candidate cannot tie the clear count.
    order = sorted(range(size), key=lambda i: previous[i][2]) if previous else range(size)
    needed = rank(previous)[0]
    scores = [None] * size
    for count, index in enumerate(order, 1):
        scores[index] = episode(level, seeds[index], weights, cache)
        needed -= scores[index][2]
        if needed > size - count:
            return None
    return scores


def child(weights, rng):
    if len(weights) == 6:
        # Preserve the learned baseline. Search individual action corrections,
        # hidden units and landing offsets independently.
        layer = rng.choice([5, 5, 5, 4, 3] + ([2] if weights[2] else []))
        result = list(weights)
        result[layer] = list(weights[layer])
        count = rng.randint(1, 3)
        for i in rng.sample(range(len(weights[layer])), count):
            scale = rng.choice((0.05, 0.16, 0.4, 0.8))
            result[layer][i] = [
                v + rng.gauss(0, scale) if rng.random() < 0.5 else v for v in weights[layer][i]
            ]
        return result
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


def ready(record):
    return rank(record["scores"])[0] * 10 >= len(record["scores"]) * TARGET


def layouts(level, epoch, anchors):
    # Rehearse previous clears and failures, then stream 16 new simulated layouts.
    start = 1_000_000 + level * 10_000 + (epoch % 625) * 16
    return anchors + list(range(start, start + 16))


def search(level, directory, warm, batch, cache, expanded=False):
    path = directory / f"stage{level}.json"
    if path.exists():
        record = json.loads(path.read_text())
        if record["level"] != level or "scores" not in record:
            raise ValueError(f"Invalid training state in {path}")
        if expanded != ("epoch" in record):
            raise ValueError("Use a separate output directory for expanded checkpoints")
        if expanded and (record["trial"] >= record["refresh"] or record.get("retry", False)):
            record["retry"] = False
            record["epoch"] += 1
            record["refresh"] = record["trial"] + 24
            record["seeds"] = layouts(level, record["epoch"], record["seeds"][:4])
            for key in list(cache):
                if key[0] == level and key[1] not in record["seeds"]:
                    del cache[key]
            record["scores"] = challenge(level, record["weights"], [], cache, seeds=record["seeds"])
            write(path, record)
        elif not expanded and record.get("checked") == record["weights"]:
            # Refresh the training set after poor transfer, keeping evaluation seeds separate.
            record["seed"] -= SIZE
            record["scores"] = challenge(level, record["weights"], [], cache, record["seed"])
            cache.clear()
            write(path, record)
    elif expanded:
        parent = json.loads(((warm or MODEL_DIR) / path.name).read_text())
        if parent["level"] != level:
            raise ValueError("Mismatched source checkpoint")
        weights = expand(parent["weights"], random.Random(1700 + level))
        prior = parent.get("scores", [])
        order = sorted(range(SIZE), key=lambda i: not prior[i][2]) if len(prior) == SIZE else range(SIZE)
        anchors = [parent["seed"] + i for i in order[:4]]
        seeds = layouts(level, 0, anchors)
        scores = challenge(level, weights, [], cache, seeds=seeds)
        record = dict(
            level=level,
            trial=0,
            seed=parent["seed"],
            weights=weights,
            scores=scores,
            seeds=seeds,
            epoch=0,
            refresh=24,
        )
        write(path, record)
    else:
        w = RLPolicy.load(level).weights
        record = dict(level=level, trial=0, seed=TRAIN, weights=w, scores=challenge(level, w, [], cache))
        write(path, record)
    print(level, "starting", record["trial"], rank(record["scores"]), flush=True)
    for _ in range(batch):
        trial = record["trial"] + 1
        rng = random.Random(100 * trial + level)
        if expanded and ready(record) and record.get("checked") != record["weights"]:
            break
        if trial == 1 and warm and not expanded:
            w = RLPolicy.load(level, warm).weights
        else:
            w = child(record["weights"], rng)
        scores = challenge(level, w, record["scores"], cache, record["seed"], record.get("seeds"))
        record["trial"] = trial
        if scores and rank(scores) > rank(record["scores"]):
            record.update(weights=w, scores=scores)
            print(level, "improved", trial, rank(scores), flush=True)
        write(path, record)
        if ready(record) and record.get("checked") != record["weights"]:
            break
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("rl_runs/search"))
    parser.add_argument("--warm-start", type=Path)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--until-target", action="store_true", help="Keep going until every stage passes")
    parser.add_argument("--expanded", action="store_true", help="Train the symmetric residual controller")
    args = parser.parse_args()
    root = args.output
    if args.expanded and root == Path("rl_runs/search"):
        root = Path("rl_runs/vision")
    if args.warm_start and args.warm_start.resolve() == root.resolve():
        parser.error("Use separate source and output directories")
    if root.resolve() == MODEL_DIR.resolve() or min(args.batch, args.rounds) < 1:
        parser.error("Use a separate output directory and positive counts")
    root.mkdir(exist_ok=True, parents=True)
    status = root / "progress.json"
    state = (
        json.loads(status.read_text())
        if status.exists()
        else dict(next_seed=2_000_000 if args.expanded else 200000, passed={}, expanded=args.expanded)
    )
    if state.get("expanded", False) != args.expanded:
        parser.error("Incompatible training directory")
    if state.get("complete"):
        return
    cache = {}
    rounds = 0
    while args.until_target or rounds < args.rounds:
        rounds += 1
        for level in (4, 6, 5, 3, 1, 2) if args.expanded else (5, 1, 4, 2, 6, 3):
            key = str(level)
            if key in state["passed"] and (root / f"stage{level}.json").exists():
                continue
            record = search(level, root, args.warm_start, args.batch, cache, args.expanded)
            if not ready(record) or record.get("checked") == record["weights"]:
                continue
            seed = state["next_seed"]
            state["next_seed"] += 20
            write(status, state)
            wins = sum(
                rollout(level, s, record["weights"], training=False)[2] for s in range(seed, seed + 20)
            )
            print(level, "validation", seed, wins, "/20", flush=True)
            record["checked"] = record["weights"]
            record["retry"] = True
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
