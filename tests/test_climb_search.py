import random
from copy import deepcopy

from trust_issues import climb_search as cs
from trust_issues.ai.rl_policy import RLPolicy
from trust_issues.config import FIXED_DT
from trust_issues.entities import PlayerExplorer
from trust_issues.math_utils import RectF, Vec2


def test_search_never_changes_parent():
    parent = cs.policy(dict(weights=RLPolicy.load(4).weights))
    original = deepcopy(parent)
    for i in range(50):
        cs.candidate(parent, random.Random(i))
    assert parent == original


def test_ground_timing_and_reflection_roundtrip(tmp_path):
    w = RLPolicy.load(4).weights
    from trust_issues.ai.vision import expand

    w = expand(w, random.Random(2))
    cs.write(tmp_path / "stage4.json", dict(level=4, weights=w, controls=dict(ground_period=6, mirror=True)))
    left = RLPolicy.load(4, tmp_path)
    right = RLPolicy(w)
    for policy, sign in [(left, 1), (right, -1)]:
        policy.trace = []
        player = PlayerExplorer(Vec2(640, 600))
        player.on_floor = True
        portal = RectF(620 + sign * 500, 176, 40, 62)
        solids = [(RectF(620 - sign * 120, 600, 40, 40), None)]
        policy.compute_controls(player, FIXED_DT, (), (), (), (), (), (), (), solids=solids, portal=portal)
    assert left.left == 5 and right.left == 7
    assert left.trace == right.trace


def test_full_clear_beats_any_failed_climb(monkeypatch):
    results = iter([(3700, 600, False), (4390, 611, True), (-80, 100, False)])
    monkeypatch.setattr(cs, "rollout", lambda *args, **kwargs: next(results))
    high, clear, pit = cs.score(4, 1, [{}, {}, {}])
    assert clear > high > pit


def test_demo_requires_more_clears_on_matched_seeds(tmp_path, monkeypatch):
    (tmp_path / "working").mkdir()
    path = tmp_path / "stage4.json"
    parent = dict(level=4, weights=[], controls={})
    cs.write(path, parent)
    cs.write(tmp_path / "working" / path.name, dict(weights=[], controls=dict(ground_period=6)))
    state = dict(trial=4, validation={}, passed={})
    monkeypatch.setattr(cs, "candidate", lambda p, rng: p)
    evaluations = iter([[(0, 1, 0)] * 4, [(2, 3, 0), (2, 10, 0)], [(0, 1, 0)] * 4, [(2, 3, 0), (3, 1, 0)]])
    monkeypatch.setattr(cs, "compare", lambda *args: next(evaluations))
    cs.search(None, tmp_path, tmp_path, state, 4)
    assert cs.read(path) == parent
    cs.search(None, tmp_path, tmp_path, state, 4)
    assert cs.read(path)["controls"] == dict(ground_period=6)
