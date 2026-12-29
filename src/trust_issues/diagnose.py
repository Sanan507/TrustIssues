"""Compare frozen policies across the same seeds, with one CSV row per first attempt."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from .ai.rl_policy import MODEL_DIR
from .train_rl import rollout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=MODEL_DIR)
    parser.add_argument("--levels", nargs="+", type=int, choices=range(1, 7), default=range(1, 7))
    parser.add_argument("--seed", type=int, default=90000)
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("Use at least one attempt")
    records = {}
    for level in args.levels:
        path = args.directory / f"stage{level}.json"
        record = json.loads(path.read_text())
        if record["level"] != level:
            parser.error(f"Wrong level in {path}")
        if "epoch" in record and args.seed < 1_070_000 and args.seed + args.runs > 1_010_000:
            parser.error("Choose seeds outside the expanded training pool")
        if record.get("algorithm") == "skill_bandit":
            if args.seed < 300000000 and args.seed + args.runs > 30000000:
                parser.error("Choose seeds outside skill training")
            records[level] = record
            continue
        pool = 10000 if record.get("algorithm") == "ppo" else 10
        if args.seed < record["seed"] + pool and args.seed + args.runs > record["seed"]:
            parser.error(f"Choose seeds outside the current training batch for stage {level}")
        records[level] = record

    fields = "level trial seed ticks outcome highest_y end_x end_y".split()
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for level, record in records.items():
        for seed in range(args.seed, args.seed + args.runs):
            row = dict(level=level, trial=record.get("trial", record.get("episodes")), seed=seed)
            policy = None
            if record.get("algorithm") == "skill_bandit":
                from .ai.climber import Climber

                policy = Climber(record)
            _, row["ticks"], _ = rollout(
                level,
                seed,
                record.get("weights", []),
                training=False,
                audit=row,
                controls=record.get("controls"),
                policy=policy,
            )
            writer.writerow(row)
            sys.stdout.flush()


if __name__ == "__main__":
    main()
