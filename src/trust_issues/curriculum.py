"""Training-only reverse starts. The controller never receives these coordinates."""

import json

from .league import write
from .math_utils import Vec2

# Horizontal practice bands in level 4 coordinates. Level 6 mirrors the geometry.
BANDS = (
    (960, 1030, 240),
    (800, 920, 240),
    (440, 560, 240),
    (240, 320, 280),
    (480, 600, 360),
    (800, 960, 360),
    (1120, 1200, 440),
    (920, 1000, 520),
    (680, 800, 600),
)
FULL = len(BANDS)
SHORT = FULL + 1  # Additional approach to the overhead jump, outside the numbered sequence.


def place(d, lesson, rng):
    """Try clear, supported starts. Fall back to the untouched real spawn."""
    if lesson == FULL:
        return FULL
    if d.level_number not in (4, 6) or not 0 <= lesson <= SHORT:
        raise ValueError("Invalid climb or lesson")
    left, right, y = (410, 450, 360) if lesson == SHORT else BANDS[lesson]
    choices = list(range(left, right + 1, 10))
    rng.shuffle(choices)
    solids = d._collect_solid_rects()
    player = d.player
    original = player.position
    for x in choices:
        if d.level_number == 6:
            x = 1280 - x
        if any((col, int(y // 40)) not in d._live_solid_cells for col in ((x - 10) // 40, (x + 10) // 40)):
            continue
        player.position = Vec2(x, y)
        body = player.aabb
        if any(body.intersects(rect) for rect, _ in solids):
            continue
        if any(s.visible and s.hurt_rect.intersects(body) for s in d.spikes):
            continue
        if any(body.intersects(portal.hitbox) for portal in d.exit_portals):
            continue
        # Preserve spawn_position: the climbing policy uses it for the horizontal axis.
        d.predictor.reset(player.position)
        return lesson
    player.position = original
    return FULL


def schedule(lesson, count, rng):
    if count < 4:
        raise ValueError("Curriculum batches require at least four attempts")
    review = max(1, count // 4)
    # At the easiest lesson there is nothing to review yet.
    earlier = [rng.randrange(lesson) for _ in range(review)] if lesson else []
    batch = [lesson] * (count - 1 - len(earlier)) + earlier + [FULL]
    rng.shuffle(batch)
    return batch


def adjust(state, outcomes):
    """Use only on-task attempts, excluding reviews and obstructed starts."""
    current = state["lesson"]
    history = state.setdefault("history", [])
    history.extend(int(won) for lesson, won in outcomes if lesson == current)
    if len(history) < 15:
        return
    rate = sum(history) / len(history)
    if current == 4 and state.get("short"):
        if rate >= 0.70:
            state["short"] = False
        elif rate < 0.20:
            state["lesson"] = 3
    elif current == 4 and rate < 0.20:
        state["short"] = True
    elif rate >= 0.70 and current < FULL:
        state["lesson"] += 1
    elif rate < 0.20 and current > 0:
        state["lesson"] -= 1
    state["history"] = []


def mixed_schedule(lesson, count, rng):
    """Keep real starts and lower transitions in every upper-jump practice block."""
    if count < 4:
        raise ValueError("Mixed practice requires at least four attempts")
    real = count // 2
    # Rotate the lower ledges independently of promotion on the upper ones.
    lower = max(1, count // 8)
    review = count // 8 if lesson else 0
    batch = [FULL] * real + [rng.randrange(5, FULL) for _ in range(lower)]
    batch += [rng.randrange(lesson) for _ in range(review)]
    batch += [lesson] * (count - len(batch))
    rng.shuffle(batch)
    return batch


def train_batch(r, count, rng, collect, *, mixed=False):
    state = r.setdefault("curriculum", dict(lesson=0))
    lesson = state["lesson"]
    steps = []
    outcomes = []
    short = lesson == 4 and state.get("short", False)
    sampler = mixed_schedule if mixed else schedule
    for requested in sampler(lesson, count, rng):
        if short and requested == 4:
            requested = SHORT
        seed = r["seed"] + r["episodes"] % 10000
        trajectory, win, actual = collect(r["level"], seed, r["weights"], r["critic"], rng, lesson=requested)
        steps.extend(trajectory)
        outcomes.append((4 if actual == SHORT else actual, win))
        r["episodes"] += 1
    adjust(state, outcomes)

    def summary(target):
        subset = [win for start, win in outcomes if start == target]
        return f"{sum(subset)}/{len(subset)}"

    line = f"lesson {lesson}/{FULL} focus {summary(lesson)} original {summary(FULL)} next {state['lesson']}"
    if lesson == 4:
        line += " approach short" if short else " approach normal"
    return steps, line


def restore(r, previous):
    old = json.loads(previous.read_text())
    if old["level"] != r["level"] or not old.get("full"):
        raise ValueError("Mismatched restoration checkpoint")
    for name in ("weights", "critic", "moments"):
        r[name] = old[name]
    r["curriculum"].update(drops=0, history=[], restored_from=old["trial"])


def lesson_checkpoint(root, r, before):
    """Snapshot the policy that earned promotion, before applying the next gradient."""
    after = r["curriculum"]["lesson"]
    if before == after:
        return False
    directory = root / "lessons"
    directory.mkdir(exist_ok=True)
    checkpoint = directory / f"stage{r['level']}-lesson{min(before, after)}.json"
    if after > before:
        write(checkpoint, r)
        return False
    # A hard new lesson alone is not evidence that the previous skill was lost.
    # Keep the current weights and only restore if the easier lesson itself regresses.
    if after == 3 and before == 4:
        return False
    if before == 3 and (directory / f"stage{r['level']}-lesson3.json").exists():
        checkpoint = directory / f"stage{r['level']}-lesson3.json"
    if checkpoint.exists():
        restore(r, checkpoint)
        return True
    return False


def guard(root, path, r, wins, best, *, compare):
    """Roll back parameters and optimizer together after two clear regressions."""
    state = r["curriculum"]
    previous = root / "best" / path.name
    if wins >= best:
        state["drops"] = 0
    else:
        state["drops"] = state.get("drops", 0) + 1
    restored = False
    if state["drops"] >= 2 and previous.exists():
        # Compare both policies on the very same layouts before replacing weights.
        old_wins = compare(json.loads(previous.read_text())["weights"])
        state["drops"] = 0
        state["paired_best"] = old_wins
        # Avoid undoing several mixed batches for a single extra clear out of 20.
        margin = 2 if state.get("mixed") else 1
        if old_wins >= wins + margin:
            restore(r, previous)
            restored = True
    write(path, r)
    return restored


def resume_from(root, source):
    """Fork a stopped full run once. Keep its seed cursor and passed policies."""
    status = root / "progress.json"
    if status.exists():
        if not json.loads(status.read_text()).get("curriculum"):
            raise ValueError("Choose a separate curriculum folder")
        return
    if root.resolve() == source.resolve() or any(root.glob("stage*.json")):
        raise ValueError("Use an empty curriculum folder")
    state = json.loads((source / "progress.json").read_text())
    if not state.get("full") or state.get("curriculum"):
        raise ValueError("Expected a full PPO source")
    files = {}
    for level in range(1, 7):
        name = f"stage{level}.json"
        for relative in (name, "best/" + name):
            path = source / relative
            if not path.exists() and relative != name and str(level) not in state["validation"]:
                continue
            r = json.loads(path.read_text())
            if r["level"] != level or not r.get("full") or r["algorithm"] != "ppo":
                raise ValueError(f"Invalid full PPO checkpoint {path}")
            files[relative] = r
        if level in (4, 6):
            files[name]["curriculum"] = dict(lesson=0)
    (root / "best").mkdir(parents=True, exist_ok=True)
    for relative, data in files.items():
        write(root / relative, data)
    state["curriculum"] = True
    write(status, state)
