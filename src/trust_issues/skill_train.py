"""Learn skill selection on fresh layouts. Run with python -m trust_issues.skill_train."""

import argparse
import json
import random
import secrets
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .ai.climber import Climber
from .ai.rl_policy import RLPolicy
from .app import TrustIssuesApp
from .config import FIXED_DT
from .director import TrapDirector
from .league import write
from .storage import LocalStorage

ROOT = Path("rl_runs/skills")
BASE = Path("rl_runs/climb_demo")


def read(path):
    return json.loads(path.read_text())


def initialize(level):
    name = f"stage{level}.json"
    experts = {}
    for folder in ["climb_demo", "vision", "curriculum", "showcase", "prevision"]:
        record = read(BASE.parent / folder / name)
        experts[folder] = dict(weights=record["weights"], controls=record.get("controls", {}))
    experts["mirror"] = dict(
        weights=read(BASE.parent / "showcase/stage6.json")["weights"], controls=dict(mirror=level == 4)
    )
    options = []
    for section in range(6):
        names = ["climb_demo", "showcase", "curriculum"]
        if level == 4:
            names += ["vision", "prevision", "mirror"]
        choices = [[n, 0] for n in names]
        if section in (1, 2, 3, 4):
            for distance in {1: [18, 45], 2: [12, 50], 3: [30, 90], 4: [-12, 8]}[section]:
                choices.append(["climb_demo", distance])
        options.append(choices)
    return dict(level=level, algorithm="skill_bandit", experts=experts, options=options, stats={}, episodes=0)


def add_openers(record):
    # Append only, so previously learned arm indices remain valid on resume.
    for distance in (130, 175, 210):
        option = ["climb_demo", distance]
        if option not in record["options"][0]:
            record["options"][0].append(option)


def attempt(level, seed, record, training):
    random.seed(seed)
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False), bot_enabled=True)
    app.game_state.begin_level(level)
    if record.get("algorithm") == "skill_bandit":
        bot = Climber(record, random.Random(seed + 1000000000) if training else None)
    else:
        bot = RLPolicy(record["weights"], **record.get("controls", {}))
    director = TrapDirector(level, app.game_state, app.audio, app.assets, random.Random(seed), rl_policy=bot)
    for _ in range(720):
        director.step(FIXED_DT)
        if director.last_cleared_portal_pos is not None or director.player.is_dead:
            break
    clear = int(director.last_cleared_portal_pos is not None)
    if training:
        return clear, bot.layout, bot.events
    return clear


def learn(record, result):
    clear, layout, events = result
    record["episodes"] += 1
    seen = set()
    for j, (section, arm) in enumerate(events):
        if (section, arm) in seen:
            continue
        seen.add((section, arm))
        following = events[j + 1][0] if j + 1 < len(events) else (6 if clear else section)
        reward = 0.6 * (following > section) + 0.4 * clear
        for key in [str(section), f"{section}:{layout}"]:
            row = record["stats"].setdefault(key, {}).setdefault(str(arm), [0, 0])
            row[0] += 1
            row[1] += reward


def paired(level, seed, current, challenger):
    return attempt(level, seed, current, False), attempt(level, seed, challenger, False)


def run(rounds):
    ROOT.mkdir(exist_ok=True, parents=True)
    for level in (4, 6):
        deployed = ROOT / f"stage{level}.json"
        if deployed.exists() and "climb" in read(deployed):
            raise RuntimeError("Climb search is active. Use python -m trust_issues.tune_climbs")
    status = ROOT / "progress.json"
    state = read(status) if status.exists() else dict(round=0, validation={}, passed={})
    for level in range(1, 7):
        name = f"stage{level}.json"
        if not (ROOT / name).exists():
            write(ROOT / name, read(BASE / name))
    with ProcessPoolExecutor(4) as pool:
        while not rounds or state["round"] < rounds:
            state["round"] += 1
            for level in (4, 6):
                key = str(level)
                if key in state["passed"]:
                    continue
                path = ROOT / f"working{level}.json"
                record = read(path) if path.exists() else initialize(level)
                if level == 4:
                    add_openers(record)
                seeds = random.sample(range(30000000, 300000000), 12)
                jobs = [pool.submit(attempt, level, seed, record, True) for seed in seeds]
                results = [f.result() for f in jobs]
                for result in results:
                    learn(record, result)
                write(path, record)
                print(
                    level,
                    "episodes",
                    record["episodes"],
                    "clears",
                    sum(r[0] for r in results),
                    "highest sections",
                    [max(e[0] for e in r[2]) for r in results],
                    flush=True,
                )
            if state["round"] % 6 == 2:
                for level in (4, 6):
                    key = str(level)
                    if key in state["passed"]:
                        continue
                    path = ROOT / f"stage{level}.json"
                    current = read(path)
                    challenger = read(ROOT / f"working{level}.json")
                    seeds = random.sample(range(400000000, 800000000), 20)
                    jobs = [pool.submit(paired, level, seed, current, challenger) for seed in seeds]
                    pairs = [job.result() for job in jobs]
                    old, new = map(sum, zip(*pairs))
                    if new > old:
                        write(path, challenger)
                    state["validation"][key] = dict(old=old, new=new, seeds=seeds, results=pairs)
                    print(level, "validation incumbent", old, "challenger", new, "of 20", flush=True)
                    if max(old, new) >= 18:
                        state["passed"][key] = max(old, new)
                    write(status, state)
            write(status, state)
            if len(state["passed"]) == 2:
                for level in (4, 6):
                    record = read(ROOT / f"stage{level}.json")
                    seeds = random.sample(range(800000000, 900000000), 100)
                    jobs = [pool.submit(attempt, level, s, record, False) for s in seeds]
                    wins = sum(j.result() for j in jobs)
                    state.setdefault("test", {})[str(level)] = dict(wins=wins, seeds=seeds)
                    if wins < 90:
                        del state["passed"][str(level)]
                write(status, state)
                if len(state["passed"]) == 2:
                    return


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=0)
    args = parser.parse_args()
    random.seed(secrets.randbits(64))
    run(args.rounds)
