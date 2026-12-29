"""Episodic reinforcement learning via direct evolutionary policy search on CPU."""

import argparse
import json
import random
from pathlib import Path

from .ai.rl_policy import MODEL_DIR, RLPolicy
from .app import TrustIssuesApp
from .config import FIXED_DT
from .director import TrapDirector
from .storage import LocalStorage


class LandingReward:
    """Only count sustained support. Repeating a jump cannot accumulate bonuses."""

    def __init__(self, spawn):
        self.spawn = spawn
        self.streak = 0
        self.tier = None
        self.starts = {}
        self.best = 0.0

    def update(self, p, grounded):
        if not grounded:
            self.streak = 0
            return self.best
        tier = max(0, round((self.spawn.y - p.y) / 40))
        self.streak = self.streak + 1 if tier == self.tier else 1
        self.tier = tier
        if self.streak >= 3:
            start = self.starts.setdefault(tier, p.x if tier else self.spawn.x)
            # A new tier dominates even a full-width run across the previous one.
            score = 340 * tier + min(300, abs(p.x - start) * 0.25)
            self.best = max(self.best, min(4000, score))
        return self.best


def rollout(level, seed, weights, *, training=True, trace=None, audit=None, controls=None, policy=None):
    random.seed(seed)
    game = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False), bot_enabled=True)
    game.game_state.begin_level(level)
    if policy is None:
        policy = RLPolicy(weights, trace=trace, **(controls or {}))
    d = TrapDirector(level, game.game_state, game.audio, game.assets, random.Random(seed), rl_policy=policy)
    spawn = d.player.position
    if audit is not None:
        audit.update(outcome="timeout", highest_y=spawn.y)
        d.player.on_died.append(lambda reason: audit.update(outcome=reason))
    best = 0
    landings = {}
    stable = LandingReward(spawn) if level in (4, 6) and len(weights) == 6 else None
    improved = 0
    for tick in range(720 if level in (4, 6) else 360):
        d.step(FIXED_DT)
        if audit is not None:
            audit["end_x"], audit["end_y"] = d.player.position.as_int_tuple()
            if d.player.on_floor:
                audit["highest_y"] = min(audit["highest_y"], d.player.position.y)
        if d.last_cleared_portal_pos is not None:
            if audit is not None:
                audit["outcome"] = "clear"
            return 5000 - tick, tick + 1, True
        if d.player.is_dead:
            return best - 80, tick + 1, False
        p = d.player.position
        progress = abs(p.x - spawn.x)
        if stable is not None:
            progress = stable.update(p, d.player.on_floor)
        elif level in (4, 6):
            climb = spawn.y - p.y
            if d.player.on_floor:
                x, y = p.as_int_tuple()
                start = landings.setdefault(y, x)
                progress = 9 * climb + abs(x - start) * 0.5 + progress * 0.1 if climb > 0 else progress
        if progress > best + 4:
            best = progress
            improved = tick
        if training and tick - improved > 130:
            break
    return best - 100, tick + 1, False


def initial(rng):
    first = [[rng.gauss(0, 0.45) for _ in range(38)] for _ in range(12)]
    last = [
        [rng.gauss(0, 0.35) for _ in range(12)] + [bias] for bias in (0.7, -1.2, -1.6, 1.1, -1.0, 0.8, -1.0)
    ]
    return first, last


def mutate(weights, rng):
    scale = rng.choice((0.08, 0.2, 0.4))
    return [
        [[x + rng.gauss(0, scale) if rng.random() < 0.28 else x for x in row] for row in layer]
        for layer in weights
    ]


def save(path, level, trial, seed, weights):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(level=level, trial=trial, seed=seed, weights=weights)))
    temp.replace(path)


def refine(level, weights, trials, seed, directory):
    rng = random.Random(seed + level)
    elite = []
    best = -1e9
    path = directory / f"stage{level}.json"
    for i in range(trials):
        if i % 10 == 0:
            print(f"Stage {level} training candidate {i + 1}/{trials}", flush=True)
        parent = rng.choice(elite)[1] if elite and i % 3 else weights
        if i == 0:
            w = weights
        elif i % 2 and len(parent) == 3:
            memory = [row.copy() for row in parent[2]]
            for row in memory:
                if rng.random() < 0.35:
                    continue
                for index in range(7):
                    row[index] += rng.gauss(0, 1.2)
            w = [parent[0], parent[1], memory]
        else:
            w = mutate(parent, rng)
        score, ticks, win = rollout(level, seed + i % 8, w)
        if win:
            # Check how well a clear transfers before promoting the policy.
            other = (k for k in range(8) if k != i % 8)
            scores = [score] + [rollout(level, seed + k, w)[0] for k in other]
            score = sum(scores) / len(scores)
        if score > best:
            best = score
            print(
                f"New best stage={level} trial={i + 1} reward={score:.1f} ticks={ticks} clear={win}",
                flush=True,
            )
            save(path, level, i + 1, seed, w)
        if not any(old == score for old, _ in elite):
            elite.append((score, w))
            elite.sort(key=lambda pair: -pair[0])
            del elite[5:]
        if best > 4200:
            break


def train(level, trials, seed, directory):
    rng = random.Random(seed + level)
    elite = []
    best = -1e9
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / f"stage{level}.json"
    for i in range(trials):
        if i % 10 == 0:
            print(f"Stage {level} training candidate {i + 1}/{trials}", flush=True)
        w = initial(rng) if not elite or i % 4 == 0 else mutate(rng.choice(elite)[1], rng)
        score, ticks, win = rollout(level, seed + i % 5, w)
        if win:
            # Reuse the first episode and verify on the remaining training layouts.
            other = (k for k in range(5) if k != i % 5)
            score = (score + sum(rollout(level, seed + k, w)[0] for k in other)) / 5
        elite.append((score, w))
        elite.sort(key=lambda pair: -pair[0])
        del elite[4:]
        if score > best:
            best = score
            save(path, level, i + 1, seed, w)
            print(
                f"New best stage={level} trial={i + 1} reward={score:.1f} ticks={ticks} clear={win}",
                flush=True,
            )
        if best > 4600:
            break


def evaluate(level, directory, seed, runs):
    record = json.loads((directory / f"stage{level}.json").read_text())
    pool = 10000 if record.get("algorithm") == "ppo" else 8
    if seed < record["seed"] + pool and seed + runs > record["seed"]:
        raise ValueError("Choose evaluation seeds outside the training set.")
    wins = 0
    for layout in range(seed, seed + runs):
        _, ticks, win = rollout(level, layout, record["weights"], training=False)
        print(f"stage={level} seed={layout} cleared={win} ticks={ticks}", flush=True)
        wins += int(win)
    print(f"Stage {level} first-attempt clears {wins}/{runs}", flush=True)
    return wins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--levels", type=int, choices=range(1, 7), nargs="+", default=list(range(1, 7)))
    parser.add_argument("--trials", type=int, default=40)
    parser.add_argument("--seed", type=int, default=33000)
    parser.add_argument("--practice", type=int, default=1000, help="Bare-platform trials on stages 4 and 6")
    parser.add_argument("--output", type=Path, help="Directory for weights")
    parser.add_argument("--warm-start", type=Path, help="Initialize from an existing RL checkpoint directory")
    parser.add_argument("--evaluate-only", action="store_true")
    parser.add_argument("--eval-seed", type=int, default=50000)
    parser.add_argument("--eval-runs", type=int, default=5)
    args = parser.parse_args()
    if min(args.trials, args.eval_runs) <= 0 or args.practice < 0:
        parser.error("Use positive trial and evaluation counts and nonnegative practice")
    directory = args.output or (MODEL_DIR if args.evaluate_only else Path("rl_runs"))
    if not args.evaluate_only:
        directory.mkdir(parents=True, exist_ok=True)
    for level in args.levels:
        if not args.evaluate_only:
            if args.eval_seed < args.seed + 8 and args.eval_seed + args.eval_runs > args.seed:
                parser.error("Choose separate training and evaluation seed ranges")
            if args.warm_start:
                weights = RLPolicy.load(level, args.warm_start).weights
                refine(level, weights, args.trials, args.seed, directory)
            elif level in (4, 6) and args.practice:
                from .climb import evolve

                weights = evolve(level, args.practice, 711)
                refine(level, weights, args.trials, args.seed, directory)
            else:
                train(level, args.trials, args.seed, directory)
        evaluate(level, directory, args.eval_seed, args.eval_runs)


if __name__ == "__main__":
    main()
