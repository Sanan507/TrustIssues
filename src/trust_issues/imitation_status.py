"""Report only completed, independent first attempts for the selected student."""

import json
from collections import Counter
from pathlib import Path


def show(root, level):
    path = root / f"progress{level}.json"
    if not path.exists():
        print(f"Stage {level} - waiting for data")
        return
    record = json.loads(path.read_text())
    best = record.get("best") or record["rounds"][0]["tag"]
    selected = next(item for item in record["rounds"] if item["tag"] == best)
    print(f"Stage {level} - student {best}")
    for key, limit in (("validation", 24), ("test", 100)):
        rows = selected[key]
        counts = Counter(r[1] for r in rows)
        print(f"  {key} - {counts['clear']} clears in {len(rows)} attempts of {limit}")
    passed = (
        len(selected["test"]) == 100
        and len({r[0] for r in selected["test"]}) == 100
        and sum(r[1] == "clear" for r in selected["test"]) >= 90
    )
    print("  90% verified on this test" if passed else "  90% has not been verified for this checkpoint")
    latest = record["rounds"][-1]
    if latest["tag"] != best:
        print(
            f"  Candidate {latest['tag']} - {len(latest['training'])} training episodes, "
            f"{len(latest['validation'])} validation attempts"
        )
    print()


if __name__ == "__main__":
    for level in (4, 6):
        show(Path("rl_runs/imitation"), level)
