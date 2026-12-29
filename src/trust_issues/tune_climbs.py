"""Matched, full-attempt policy search for the two mirrored climbs."""

import argparse
import random
import secrets
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .ai.climber import Climber
from .league import write
from .skill_train import ROOT, read
from .train_rl import rollout

# Initial elites from the opening, turn and finish sweeps. Mutate a single
# timing at once so a useful prefix is not discarded when testing the finish.
DEFAULTS = {
    4: dict(first=150, second=465, third=815, middle=805, trigger=210, lift=1000, turn=1054, finish=160),
    6: dict(
        first=130, second=465, third=765, middle=805, trigger=-80, lift=1000, turn=1054, finish=160, upper=365
    ),
}
GRID = {
    "first": (110, 130, 150, 175, 195),
    "second": (440, 465, 490, 515),
    "third": (745, 765, 790, 815, 830),
    "middle": (780, 795, 805, 820),
    "trigger": (-160, -80, 0, 125, 210),
    "lift": (970, 985, 1000, 1015),
    "turn": (1045, 1054, 1064, 1080),
    "finish": (100, 160, 215, 305),
    "upper": (358, 365, 372),
}


def mutate(params, rng):
    key = rng.choice([key for key in GRID if key in params])
    value = rng.choice([v for v in GRID[key] if v != params[key]])
    return {**params, key: value}


def evaluate(level, seed, record):
    policy = Climber(record)
    audit = {}
    _, ticks, clear = rollout(level, seed, [], training=False, audit=audit, policy=policy)
    return dict(
        seed=seed,
        clear=int(clear),
        ticks=ticks,
        section=policy.best,
        outcome=audit["outcome"],
        region=policy.region,
    )


def rank(rows):
    # Progress and speed only break training ties. Deployment requires extra portal clears.
    return (
        sum(r["clear"] for r in rows),
        sum(r["section"] for r in rows),
        -sum(r["ticks"] for r in rows if r["clear"]),
    )


def improves(old, new):
    prior = {row["seed"]: row["clear"] for row in old}
    trial = {row["seed"]: row["clear"] for row in new}
    if len(old) != len(prior) or len(new) != len(trial) or prior.keys() != trial.keys():
        raise ValueError("Expected exactly one attempt per policy on the same layouts")
    return sum(trial.values()) > sum(prior.values())


def fit_routes(old, new):
    """Keep the original skill policy for ties and unseen regions."""
    improves(old, new)
    if {r["seed"]: r["region"] for r in old} != {r["seed"]: r["region"] for r in new}:
        raise ValueError("Mismatched starting geometry")
    return {
        key: "ledge"
        if improves([r for r in old if r["region"] == key], [r for r in new if r["region"] == key])
        else "neural"
        for key in ("low_stairs", "long_landing", "other")
    }


def compare(pool, level, seeds, records):
    jobs = [[pool.submit(evaluate, level, seed, record) for record in records] for seed in seeds]
    return [[job.result() for job in column] for column in zip(*jobs)]


def tune(rounds, workers, directory=ROOT):
    rng = random.Random(secrets.randbits(64))
    log = directory / "search"
    log.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        for _ in range(rounds):
            for level in (4, 6):
                stage = directory / f"stage{level}.json"
                working = log / f"candidate{level}.json"
                current = read(stage)
                parent = read(working) if working.exists() else current.get("climb", DEFAULTS[level])
                parent = {**DEFAULTS[level], **parent}
                child = mutate(parent, rng)
                seeds = rng.sample(range(300_000_000, 350_000_000), 8)
                routes = current.get("routes")
                if level == 6 and not routes:
                    pairs = compare(
                        pool,
                        level,
                        rng.sample(range(350_000_000, 400_000_000), 20),
                        [{k: v for k, v in current.items() if k != "climb"}, dict(level=level, climb=parent)],
                    )
                    routes = fit_routes(*pairs)
                    write(log / f"routing-{seeds[0]}.json", dict(routes=routes, results=pairs))
                options = [
                    dict(current, routes=routes, climb=params) if routes else dict(level=level, climb=params)
                    for params in (parent, child)
                ]
                rows = compare(pool, level, seeds, options)
                winner = int(rank(rows[1]) > rank(rows[0]))
                elite = options[winner]
                write(working, elite["climb"])
                report = dict(
                    level=level, options=[parent, child], routes=routes, results=rows, winner=winner
                )
                print(level, "training", [rank(row) for row in rows], "winner", winner, flush=True)
                deployed = {**DEFAULTS[level], **current["climb"]} if "climb" in current else None
                if deployed != elite["climb"] or current.get("routes") != routes:
                    test = rng.sample(range(800_000_000, 900_000_000), 20)
                    old, new = compare(pool, level, test, [current, elite])
                    promote = improves(old, new)
                    report.update(validation=[old, new], promoted=promote)
                    print(level, "validation", rank(old)[0], rank(new)[0], "promote", promote, flush=True)
                    if promote:
                        write(log / f"previous{level}.json", current)
                        write(stage, {**current, **elite, "controller": "ledge_search"})
                write(log / f"round-{level}-{seeds[0]}.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--directory", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.rounds < 1 or args.workers < 1:
        parser.error("Rounds and workers must be positive")
    tune(args.rounds, args.workers, args.directory)
