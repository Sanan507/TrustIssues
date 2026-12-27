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
