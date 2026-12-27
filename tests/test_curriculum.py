import json
import random

import pytest

from trust_issues import curriculum as c
from trust_issues import ppo
from trust_issues.ai.motion_planner import MotionPlanner


def test_review_and_promotion():
    batch = c.schedule(3, 8, random.Random(7))
    assert batch.count(3) == 5 and batch.count(c.FULL) == 1
    assert sum(i < 3 for i in batch) == 2
    state = {"lesson": 3}
    c.adjust(state, [(3, True)] * 11 + [(c.FULL, False)] * 7)
    assert state["lesson"] == 3
    c.adjust(state, [(3, False)] * 4)
    assert state["lesson"] == 4
    c.adjust(state, [(4, False)] * 15)
    assert state["lesson"] == 4 and state["short"]
    c.adjust(state, [(4, False)] * 15)
    assert state["lesson"] == 3
    c.adjust(state, [(3, True)] * 8 + [(3, False)] * 7)
    assert state["lesson"] == 3


@pytest.mark.parametrize("level", [4, 6])
def test_practice_spawn_and_full_identity(level, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Planner used in training")

    monkeypatch.setattr(MotionPlanner, "__init__", fail)
    w = ppo.expand(ppo.RLPolicy.load(level).weights, random.Random(3))

    def play(**kwargs):
        return ppo.collect(level, 730200 + level, w, [0.0] * ppo.WIDTH, random.Random(2), **kwargs)

    steps, _, actual = play(lesson=0)
    assert actual == 0 and steps[0].landing == 6
    normal = play()
    full = play(lesson=c.FULL)
    assert full[:2] == normal and full[2] == c.FULL


def test_restore_and_resume(tmp_path):
    source = tmp_path / "source"
    root = tmp_path / "dest"
    ppo.initialize(source, ppo.MODEL_DIR, True)
    (source / "best").mkdir()
    status = dict(full=True, next_seed=6000020, passed={"3": 19}, validation={"3": {"best": 19}})
    (source / "progress.json").write_text(json.dumps(status))
    for level in range(1, 7):
        path = source / f"stage{level}.json"
        rec = json.loads(path.read_text())
        rec.update(moments={"a": 3}, trial=5)
        path.write_text(json.dumps(rec))
        (source / "best" / path.name).write_text(json.dumps(rec))
    c.resume_from(root, source)
    assert json.loads((root / "progress.json").read_text())["passed"] == {"3": 19}
    assert (root / "stage3.json").read_bytes() == (source / "stage3.json").read_bytes()
    path = root / "stage4.json"
    r = json.loads(path.read_text())
    r.update(moments={}, critic=[], weights=[], trial=15, episodes=120)
    assert not c.guard(root, path, r, 2, 4, compare=lambda w: 0)
    assert not c.guard(root, path, r, 1, 4, compare=lambda w: 1)
    assert not c.guard(root, path, r, 1, 4, compare=lambda w: 3)
    assert c.guard(root, path, r, 1, 4, compare=lambda w: 3)
    assert r["moments"] == {"a": 3} and r["weights"] and r["critic"]
    assert r["trial"] == 15 and r["episodes"] == 120
    c.resume_from(root, source)
    assert json.loads(path.read_text()) == r
    r["curriculum"]["lesson"] = 1
    assert not c.lesson_checkpoint(root, r, 0)
    r["weights"] = []
    r["curriculum"]["lesson"] = 0
    assert c.lesson_checkpoint(root, r, 1)
    assert r["weights"]


def test_blocked_start_falls_back():
    from types import SimpleNamespace

    spawn = c.Vec2(100, 600)
    d = SimpleNamespace(
        player=SimpleNamespace(position=spawn),
        level_number=4,
        _collect_solid_rects=lambda: [],
        _live_solid_cells=set(),
    )
    assert c.place(d, 0, random.Random(2)) == c.FULL
    assert d.player.position == spawn


def test_short_approach_retries_normal_before_advancing(tmp_path):
    r = {
        "curriculum": {"lesson": 4, "short": True},
        "level": 6,
        "seed": 100,
        "episodes": 0,
        "weights": [],
        "critic": [],
    }
    seen = []

    def collect(*args, lesson):
        seen.append(lesson)
        return [], True, lesson

    for _ in range(3):
        c.train_batch(r, 8, random.Random(10), collect)
    assert seen.count(c.SHORT) == 15 and seen.count(c.FULL) == 3
    assert r["curriculum"]["lesson"] == 4 and not r["curriculum"]["short"]
    c.adjust(r["curriculum"], [(4, True)] * 15)
    assert r["curriculum"]["lesson"] == 5
    r["curriculum"]["lesson"] = 3
    assert not c.lesson_checkpoint(tmp_path, r, 4)
