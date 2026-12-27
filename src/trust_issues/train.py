"""Offline imitation learning with seeded, isolated runs of the actual game."""

from __future__ import annotations

import argparse
import json
import math
import random

from .ai.neural import ACTIONS, CHECKPOINT, INTERVAL, NeuralRunner, forward, observe
from .app import TrustIssuesApp
from .config import FIXED_DT
from .director import TrapDirector
from .storage import LocalStorage


def episode(level, seed, runner=None, collect=False, hybrid=False):
    random.seed(seed)
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False), bot_enabled=True)
    app.game_state.begin_level(level)
    director = TrapDirector(level, app.game_state, app.audio, app.assets, random.Random(seed))
    if hybrid:
        runner.attach(director)
    cleared = []
    director.on_level_cleared.append(lambda: cleared.append(True))
    examples = []
    teacher = director.bot_player.compute_controls
    next_sample = 0

    def controls(player, dt, cells, spikes, *args, solids, portal):
        nonlocal next_sample
        if runner is not None and not hybrid:
            return runner.act(player, solids, spikes, portal)
        cmd = teacher(player, dt, cells, spikes, *args, solids=solids, portal=portal)
        if collect and (tick >= next_sample or cmd["jump_pressed"] or cmd["dash_pressed"]):
            action = (cmd["move"], cmd["jump_pressed"], cmd["dash_pressed"])
            if action in ACTIONS:
                examples.append((observe(player, solids, spikes, portal), ACTIONS.index(action)))
                next_sample = tick + INTERVAL
        return cmd

    if collect or (runner and not hybrid):
        director.bot_player.compute_controls = controls
    for tick in range(420):
        director.step(FIXED_DT)
        if cleared or director.player.is_dead:
            break
    return bool(cleared), tick + 1, examples


def fit(samples, epochs, seed):
    rng = random.Random(seed)

    def matrix(n, m):
        return [[rng.uniform(-1, 1) / math.sqrt(m) for _ in range(m)] for _ in range(n)]

    weights = matrix(20, len(samples[0][0])), matrix(len(ACTIONS), 21)
    first, last = weights
    for epoch in range(epochs):
        rng.shuffle(samples)
        lr = 0.055 / (1 + 3 * epoch / epochs)
        for inputs, label in samples:
            hidden, logits = forward(weights, inputs)
            peak = max(logits)
            exps = [math.exp(z - peak) for z in logits]
            total = sum(exps)
            errors = [(int(k == label) - x / total) * lr for k, x in enumerate(exps)]
            for j, row in enumerate(first):
                grad = (1 - hidden[j] ** 2) * sum(e * out[j] for e, out in zip(errors, last))
                for i, x in enumerate(inputs):
                    row[i] += grad * x
            for row, error in zip(last, errors):
                for i, x in enumerate(hidden):
                    row[i] += error * x
    return weights


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=8)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--eval-runs", type=int, default=4)
    parser.add_argument("--eval-seed", type=int, default=20000)
    parser.add_argument("--evaluate-only", action="store_true")
    args = parser.parse_args()
    if min(args.runs, args.epochs, args.eval_runs) < 1 or args.eval_seed < args.runs:
        parser.error("Use positive counts and keep evaluation seeds outside the training range")
    levels = [1, 2, 3]
    if args.evaluate_only:
        weights = NeuralRunner.load().weights
    else:
        samples = []
        for level in levels:
            for seed in range(args.runs):
                win, _, rows = episode(level, seed, collect=True)
                if win:
                    samples.extend(rows)
            print("stage", level, "cumulative examples", len(samples), flush=True)
        if not samples:
            raise RuntimeError("No successful demonstrations")
        weights = fit(samples, args.epochs, 17)
        record = dict(levels=levels, examples=len(samples), weights=weights)
        CHECKPOINT.write_text(json.dumps(record))
    for level in levels:
        for name in ("planner", "neural", "warnings", "hybrid"):
            results = []
            for seed in range(args.eval_seed, args.eval_seed + args.eval_runs):
                runner = None if name == "planner" else NeuralRunner(None if name == "warnings" else weights)
                win, ticks, _ = episode(level, seed, runner, hybrid=name in ("warnings", "hybrid"))
                results.append((win, ticks))
            print(level, name, results, flush=True)


if __name__ == "__main__":
    main()
