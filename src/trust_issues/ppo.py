"""Standalone PPO-Clip with optional full-network PyTorch training."""

import argparse
import json
import math
import operator
import random
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from .ai.neural import forward
from .ai.rl_policy import MODEL_DIR, RLPolicy
from .ai.vision import embedding, expand
from .app import TrustIssuesApp
from .config import FIXED_DT
from .director import TrapDirector
from .league import write
from .storage import LocalStorage
from .train_rl import LandingReward, rollout

TEMP = 0.5
WIDTH = 13 + 17 + 18
ACTIONS = 7
SIZE = WIDTH * ACTIONS


def dot(a, b):
    return sum(map(operator.mul, a, b))


def encode(w, features, landing):
    h, _ = forward(w, features[:38])
    z = embedding(w, features[38:])
    heights = [0.0] * 18
    if w[2]:
        heights[landing] = 1.0
    return h + z + heights


def pack(w):
    return [
        v
        for i in range(ACTIONS)
        for v in (w[1][i] + w[5][i] + ([row[i] for row in w[2]] if w[2] else [0.0] * 18))
    ]


def unpack(w, theta):
    for i in range(ACTIONS):
        j = i * WIDTH
        w[1][i] = theta[j : j + 13]
        w[5][i] = theta[j + 13 : j + 30]
        for k, row in enumerate(w[2]):
            row[i] = theta[j + 30 + k]


def probabilities(theta, x, jump_blocked, dash_blocked):
    logits = [dot(theta[j : j + WIDTH], x) / TEMP for j in range(0, SIZE, WIDTH)]
    if jump_blocked:
        logits[3:5] = [-math.inf] * 2
    if dash_blocked:
        logits[5:7] = [-math.inf] * 2
    peak = max(logits)
    exp = [math.exp(v - peak) for v in logits]
    total = sum(exp)
    return [v / total for v in exp]


@dataclass
class Step:
    x: list
    mask: tuple
    action: int
    old: float
    value: float
    reward: float = 0.0
    advantage: float = 0.0
    target: float = 0.0
    features: list | None = None
    landing: int = 0


def gae(steps, gamma=0.99, lam=0.95):
    # Both death and the game's fixed deadline end the task. Never cross episodes.
    following = estimate = 0.0
    for step in reversed(steps):
        error = step.reward + gamma * following - step.value
        estimate = error + gamma * lam * estimate
        step.advantage = estimate
        step.target = step.value + estimate
        following = step.value


class Sampler(RLPolicy):
    def __init__(self, w, critic, rng):
        super().__init__(w)
        self.theta = pack(w)
        self.critic = critic
        self.rng = rng
        self.steps = []

    def decide(self, features, landing, jump_blocked, dash_blocked):
        x = encode(self.weights, features, landing)
        mask = (jump_blocked, dash_blocked)
        probs = probabilities(self.theta, x, *mask)
        a = self.rng.choices(range(ACTIONS), weights=probs)[0]
        self.steps.append(Step(x, mask, a, probs[a], dot(self.critic, x), features=features, landing=landing))
        return a


def collect(level, seed, w, critic, rng, *, lesson=None):
    random.seed(seed)
    game = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False), bot_enabled=True)
    game.game_state.begin_level(level)
    bot = Sampler(w, critic, rng)
    d = TrapDirector(level, game.game_state, game.audio, game.assets, random.Random(seed), rl_policy=bot)
    if lesson is not None:
        from .curriculum import place

        lesson = place(d, lesson, rng)
    spawn = d.player.position
    climb = LandingReward(spawn) if level in (4, 6) else None
    best = 0.0
    win = False
    limit = 720 if climb else 360
    for tick in range(limit):
        d.step(FIXED_DT)
        win = d.last_cleared_portal_pos is not None
        end = win or d.player.is_dead or tick + 1 == limit
        if bot.steps:
            step = bot.steps[-1]
            step.reward -= 0.001
            if end:
                step.reward += 8.0 if win else -1.0
            else:
                p = d.player.position
                score = climb.update(p, d.player.on_floor) / 600 if climb else abs(p.x - spawn.x) / 600
                # Pay only for newly achieved progress, never for standing still.
                if score > best:
                    step.reward += score - best
                    best = score
        if end:
            break
    gae(bot.steps)
    if lesson is not None:
        return bot.steps, win, lesson
    return bot.steps, win


def objective(theta, step, gradient, clip=0.2):
    p = probabilities(theta, step.x, *step.mask)
    ratio = p[step.action] / step.old
    bounded = min(1 + clip, max(1 - clip, ratio))
    raw = ratio * step.advantage
    capped = bounded * step.advantage
    if raw <= capped:
        for i, prob in enumerate(p):
            scale = raw * ((i == step.action) - prob) / TEMP
            if scale:
                offset = i * WIDTH
                for j, v in enumerate(step.x):
                    gradient[offset + j] += scale * v
    return min(raw, capped)


def adam(params, grad, state, rate, n, ascent=False):
    if not state:
        state.update(t=0, m=[0.0] * len(params), v=[0.0] * len(params))
    state["t"] += 1
    t, m, v = state["t"], state["m"], state["v"]
    divisor = max(n, math.sqrt(dot(grad, grad)) / 0.5)
    for j, val in enumerate(grad):
        g = val / divisor
        m[j] = 0.9 * m[j] + 0.1 * g
        v[j] = 0.999 * v[j] + 0.001 * g * g
        delta = rate * (m[j] / (1 - 0.9**t)) / (math.sqrt(v[j] / (1 - 0.999**t)) + 1e-8)
        params[j] += delta if ascent else -delta


def update(record, steps, rng):
    if not steps:
        raise RuntimeError("No decisions recorded")
    theta = pack(record["weights"])
    critic = record["critic"]
    mean = sum(s.advantage for s in steps) / len(steps)
    std = math.sqrt(sum((s.advantage - mean) ** 2 for s in steps) / len(steps) + 1e-8)
    for s in steps:
        s.advantage = (s.advantage - mean) / std
    for _ in range(4):
        rng.shuffle(steps)
        for start in range(0, len(steps), 64):
            batch = steps[start : start + 64]
            actor_g, critic_g = [0.0] * SIZE, [0.0] * WIDTH
            for s in batch:
                objective(theta, s, actor_g)
                error = dot(critic, s.x) - s.target
                for i, v in enumerate(s.x):
                    critic_g[i] += error * v
            adam(theta, actor_g, record["actor_opt"], 0.0005, len(batch), ascent=True)
            adam(critic, critic_g, record["value_opt"], 0.003, len(batch))
    if not all(map(math.isfinite, theta + critic)):
        raise ArithmeticError("Nonfinite PPO update")
    unpack(record["weights"], theta)


def initialize(root, source, full=False):
    root.mkdir(parents=True, exist_ok=True)
    for level in range(1, 7):
        path = root / f"stage{level}.json"
        if path.exists():
            saved = json.loads(path.read_text())
            if (
                saved.get("algorithm") != "ppo"
                or saved.get("full", False) != full
                or saved.get("level") != level
            ):
                raise ValueError("Use an empty output directory or a PPO run")
            continue
        parent = json.loads((source / path.name).read_text())
        if parent["level"] != level:
            raise ValueError("Wrong stage")
        weights = expand(parent["weights"], random.Random(level))
        write(
            path,
            dict(
                level=level,
                algorithm="ppo",
                full=full,
                trial=0,
                seed=(5000000 if full else 3000000) + level * 10000,
                source_trial=parent["trial"],
                weights=weights,
                critic=parent.get("critic", [0.0] * WIDTH) if full else [0.0] * WIDTH,
                actor_opt={},
                value_opt={},
                episodes=0,
                decisions=0,
            ),
        )


def evaluate(level, w, seed, count):
    return sum(rollout(level, s, w, training=False)[2] for s in range(seed, seed + count))


def run(root, source, rounds, episodes, full=False, curriculum=False, mixed=False):
    if mixed and not curriculum:
        raise ValueError("Mixed practice requires curriculum training")
    if curriculum:
        from .curriculum import guard, lesson_checkpoint, train_batch

        if not full or episodes < 4:
            raise ValueError("Curriculum requires full PPO and at least four episodes")
    train_step = update
    if full:
        import torch

        from .full_ppo import update as train_step

        torch.set_num_threads(1)
    if curriculum:
        from .curriculum import resume_from

        resume_from(root, source)
    else:
        initialize(root, source, full)
    status = root / "progress.json"
    state = (
        json.loads(status.read_text())
        if status.exists()
        else dict(next_seed=6000000 if full else 4000000, passed={}, validation={}, full=full)
    )
    if state.get("full", False) != full or state.get("curriculum", False) != curriculum:
        raise ValueError("Incompatible training directory")
    if state.get("complete"):
        return

    def reserve(count):
        seed = state["next_seed"]
        state["next_seed"] += count
        write(status, state)
        return seed

    while rounds is None or rounds > 0:
        if rounds is not None:
            rounds -= 1
        for level in (4, 6, 3, 5, 1, 2):
            key = str(level)
            path = root / f"stage{level}.json"
            if key in state["passed"]:
                continue
            r = json.loads(path.read_text())
            started = perf_counter()
            if full or key in state["validation"] or level in (4, 6):
                rng = random.Random(8000000 + level + 10 * r["trial"])
                if curriculum and level in (4, 6):
                    before = r["curriculum"]["lesson"]
                    practice = r["curriculum"]
                    if mixed and not practice.get("mixed"):
                        practice.update(mixed=True, history=[], drops=0)
                    steps, report = train_batch(r, episodes, rng, collect, mixed=practice.get("mixed", False))
                    if lesson_checkpoint(root, r, before):
                        # These trajectories came from the discarded policy.
                        write(path, r)
                        print(f"stage {level} {report} restored lesson checkpoint", flush=True)
                        continue
                else:
                    steps = []
                    wins = 0
                    for _ in range(episodes):
                        seed = r["seed"] + r["episodes"] % 10000
                        trajectory, win = collect(level, seed, r["weights"], r["critic"], rng)
                        wins += win
                        steps.extend(trajectory)
                        r["episodes"] += 1
                    report = f"sampled {wins}/{episodes}"
                train_step(r, steps, rng)
                r["trial"] += 1
                r["decisions"] += len(steps)
                write(path, r)
                print(
                    f"stage {level} update {r['trial']} {report} decisions {len(steps)}"
                    f" elapsed {perf_counter() - started:.2f}s",
                    flush=True,
                )
                if r["trial"] % 5 and not (full and r["trial"] == 1):
                    continue
            started = perf_counter()
            seed = reserve(20)
            wins = evaluate(level, r["weights"], seed, 20)
            print(
                f"stage {level} validation {seed} {wins}/20 elapsed {perf_counter() - started:.2f}s",
                flush=True,
            )
            best = state["validation"].get(key, {}).get("best", -1)
            if (
                curriculum
                and level in (4, 6)
                and guard(
                    root,
                    path,
                    r,
                    wins,
                    best,
                    compare=lambda weights, lvl=level, start=seed: evaluate(lvl, weights, start, 20),
                )
            ):
                print(f"stage {level} restored best trial {r['curriculum']['restored_from']}", flush=True)
            if wins > best:
                (root / "best").mkdir(exist_ok=True)
                write(root / "best" / path.name, r)
            state["validation"][key] = dict(seed=seed, wins=wins, trial=r["trial"], best=max(wins, best))
            if wins >= 18:
                state["passed"][key] = wins
            write(status, state)
        if len(state["passed"]) == 6:
            seed = reserve(100)
            scores = {}
            for level in range(1, 7):
                w = RLPolicy.load(level, root).weights
                scores[str(level)] = evaluate(level, w, seed, 100)
                print(f"stage {level} final {seed} {scores[str(level)]}/100", flush=True)
                if scores[str(level)] < 90:
                    del state["passed"][str(level)]
            state.update(test=dict(seed=seed, wins=scores), complete=min(scores.values()) >= 90)
            write(status, state)
            if state["complete"]:
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warm-start", type=Path, default=MODEL_DIR)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--full-network", action="store_true", help="Use PyTorch to update every layer")
    parser.add_argument("--episodes", type=int, default=8)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--until-target", action="store_true")
    parser.add_argument(
        "--curriculum", action="store_true", help="Continue a full PPO run with reverse starts"
    )
    parser.add_argument("--mixed", action="store_true", help="Enable persistent mixed starts for climbs")
    args = parser.parse_args()
    if args.mixed and not args.curriculum:
        parser.error("--mixed requires --curriculum")
    if args.curriculum:
        args.full_network = True
        if args.warm_start == MODEL_DIR or args.episodes < 4:
            parser.error("Use --warm-start with a full PPO run and at least four episodes")
        args.output = args.output or Path("rl_runs/curriculum")
    if args.output is None:
        args.output = Path("rl_runs/full_ppo" if args.full_network else "rl_runs/ppo")
    if args.output.resolve() in (MODEL_DIR.resolve(), args.warm_start.resolve()):
        parser.error("Choose a separate output directory")
    if min(args.rounds, args.episodes) < 1:
        parser.error("Use positive counts")
    run(
        args.output,
        args.warm_start,
        None if args.until_target else args.rounds,
        args.episodes,
        args.full_network,
        args.curriculum,
        args.mixed,
    )


if __name__ == "__main__":
    main()
