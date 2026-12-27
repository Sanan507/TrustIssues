"""The independent RL bot must never instantiate or query the motion planner."""

import random

import pytest

from trust_issues.ai.motion_planner import MotionPlanner
from trust_issues.ai.rl_policy import RLPolicy
from trust_issues.app import TrustIssuesApp
from trust_issues.config import FIXED_DT
from trust_issues.storage import LocalStorage
from trust_issues.train_rl import initial, mutate, rollout, save


def test_rl_never_calls_planner(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A standalone RL action requested the planner")

    monkeypatch.setattr(MotionPlanner, "__init__", forbidden)
    monkeypatch.setattr(MotionPlanner, "_search", forbidden)
    app = TrustIssuesApp(headless=True, start_level=1, rl_bot=True, storage=LocalStorage(persist=False))
    for level in range(1, 7):
        app.load_level(level, use_shatter=False)
        assert isinstance(app.director.bot_player, RLPolicy)
        app.step(FIXED_DT)
        assert app.director.rl_policy.left >= 0
    reward, ticks, clear = rollout(3, 50000, RLPolicy.load(3).weights, training=False)
    assert clear and reward > 4000 and ticks < 360


def test_trap_warning_interrupts_action():
    app = TrustIssuesApp(headless=True, start_level=1, rl_bot=True, storage=LocalStorage(persist=False))
    d = app.director
    policy = d.rl_policy
    spike = d.spikes[0]
    spike.visible = True
    spike.state = "RETRACTED"
    args = (d.player, FIXED_DT, set(), [spike], [], [], [], [], [])
    kwargs = dict(solids=d._collect_solid_rects(), portal=d.exit_portals[0].hitbox)
    policy.compute_controls(*args, **kwargs)
    initial_left = policy.left
    policy.compute_controls(*args, **kwargs)
    assert policy.left == initial_left - 1
    spike.state = "TELEGRAPH"
    policy.compute_controls(*args, **kwargs)
    assert policy.left == initial_left


def test_rl_checkpoint_roundtrip(tmp_path):
    rng = random.Random(7)
    weights = initial(rng)
    child = mutate(weights, rng)
    assert child[0] != weights[0]
    save(tmp_path / "stage1.json", 1, 2, 7, child)
    assert RLPolicy.load(1, tmp_path).weights == child


def test_replay_requires_same_actions_and_seed(monkeypatch):
    from trust_issues import league

    calls = []

    def run(level, seed, weights, *, training, trace):
        calls.append(seed)
        inputs = ([0.0] * 38, 0, False, False)
        action = RLPolicy(weights).decide(*inputs)
        trace.append((inputs, action))
        return (action, 1, False)

    monkeypatch.setattr(league, "rollout", run)
    weights = initial(random.Random(3))
    cache = {}
    weights[1][0][-1] = 100
    assert league.episode(1, 3, weights, cache)[0] == 0
    assert league.episode(1, 3, weights, cache)[0] == 0
    weights[1][1][-1] = 200
    assert league.episode(1, 3, weights, cache)[0] == 1
    league.episode(1, 4, weights, cache)
    assert calls == [3, 3, 4]


def test_challenge_stops_only_after_tie_impossible(monkeypatch):
    from trust_issues import league

    calls = []

    def fail(level, seed, weights, cache):
        calls.append(seed)
        return (0, 1, False)

    monkeypatch.setattr(league, "episode", fail)
    prior = [(1, 1, True)] * 9 + [(0, 1, False)]
    assert league.challenge(1, None, prior, {}) is None
    assert calls == [league.TRAIN + 9, league.TRAIN]


def test_layout_cache_isolates_returned_paths():
    from trust_issues.ai.solvability_checker import LevelSolvabilityChecker as checker
    from trust_issues.math_utils import Vec2

    args = ({(i, 15) for i in range(32)}, [], [], Vec2(100, 600), [Vec2(300, 600)], 1)
    first = checker._search_path(*args)
    assert first["path_points"]
    first["path_points"].clear()
    assert checker._search_path(*args)["path_points"]


def test_training_resumes_failed_stage_after_full_test(tmp_path, monkeypatch):
    import json
    import sys

    from trust_issues import league

    calls = []

    def play(level, seed, weights, **kwargs):
        calls.append((level, seed))
        win = level != 6 or not 200120 <= seed < 200131
        return (5000 if win else 0, 1, win)

    monkeypatch.setattr(league, "rollout", play)
    monkeypatch.setattr(sys, "argv", ["league", "--output", str(tmp_path), "--batch", "1"])
    league.main()
    status = tmp_path / "progress.json"
    first = json.loads(status.read_text())
    assert first["test"]["wins"]["6"] == 89
    assert not first["complete"]
    assert "6" not in first["passed"]
    assert len(first["passed"]) == 5
    assert sum(200120 <= seed < 200220 for _, seed in calls) == 600
    before = len(calls)
    league.main()
    assert all(level == 6 for level, _ in calls[before:])
    assert len(calls) > before


def test_diagnostics_match_original_rollout():
    weights = RLPolicy.load(3).weights
    audit = {}
    result = rollout(3, 50000, weights, training=False, audit=audit)
    assert result == rollout(3, 50000, weights, training=False)
    assert audit["outcome"] == "clear"
    assert "end_x" in audit and "end_y" in audit


def test_diagnostics_reject_overlapping_seeds(tmp_path, monkeypatch):
    import sys

    from trust_issues.diagnose import main

    save(tmp_path / "stage4.json", 4, 1, 100, initial(random.Random(1)))
    monkeypatch.setattr(
        sys, "argv", ["diagnose", "--directory", str(tmp_path), "--seed", "109", "--levels", "4"]
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
