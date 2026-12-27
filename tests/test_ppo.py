import json
import random

import pytest

from trust_issues import ppo
from trust_issues.ai.motion_planner import MotionPlanner


def test_gae_terminal():
    steps = [ppo.Step([], (), 0, 1, 0.4, 0.2), ppo.Step([], (), 0, 1, 0.6, -1)]
    ppo.gae(steps, gamma=0.9, lam=1)
    assert steps[1].target == pytest.approx(-1)
    assert steps[0].target == pytest.approx(-0.7)


def test_gradient_and_clipping():
    x = [0.5] * ppo.WIDTH
    theta = [0.01] * ppo.SIZE
    mask = (True, False)
    p = ppo.probabilities(theta, x, *mask)
    assert p[3:5] == [0, 0]
    step = ppo.Step(x, mask, 0, p[0], 0, advantage=1.5)
    grad = [0.0] * ppo.SIZE
    ppo.objective(theta, step, grad)
    for i in (0, ppo.WIDTH, 3 * ppo.WIDTH, ppo.SIZE - 1):

        def at(delta):
            t = theta.copy()
            t[i] += delta
            return ppo.objective(t, step, [0.0] * ppo.SIZE)

        assert grad[i] == pytest.approx((at(1e-5) - at(-1e-5)) / 2e-5, abs=1e-7)
    for advantage, old in [(1, p[0] / 2), (-1, p[0] * 2)]:
        step.old = old
        step.advantage = advantage
        grad = [0.0] * ppo.SIZE
        ppo.objective(theta, step, grad)
        assert not any(grad)


def test_warm_start_all_levels_and_update(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Planner used by PPO")

    monkeypatch.setattr(MotionPlanner, "__init__", forbidden)
    monkeypatch.setattr(MotionPlanner, "_search", forbidden)
    ppo.initialize(tmp_path, ppo.MODEL_DIR)
    for level in range(1, 7):
        w = ppo.RLPolicy.load(level, tmp_path).weights
        parent = ppo.RLPolicy.load(level)
        f = [0.1] * 106
        f[37] = f[-1] = 1
        assert ppo.RLPolicy(w).scores(f, 13, False, True) == parent.scores(f[:38], 13, False, True)
        probs = ppo.probabilities(ppo.pack(w), ppo.encode(w, f, 13), False, True)
        assert probs.index(max(probs)) == parent.decide(f[:38], 13, False, True)
    r = json.loads((tmp_path / "stage4.json").read_text())
    rng = random.Random(42)
    steps, _ = ppo.collect(4, 82004, r["weights"], r["critic"], rng)
    original = ppo.pack(r["weights"])
    ppo.update(r, steps, rng)
    assert original != ppo.pack(r["weights"])
    assert any(r["critic"])


def test_resume_failed_final(tmp_path, monkeypatch):
    def evaluate(level, w, seed, count):
        return 89 if level == 6 and count == 100 else count

    monkeypatch.setattr(ppo, "evaluate", evaluate)
    monkeypatch.setattr(
        ppo, "collect", lambda *args: ([ppo.Step([0] * ppo.WIDTH, (False, False), 0, 1, 0)], True)
    )
    monkeypatch.setattr(ppo, "update", lambda *args: None)
    ppo.run(tmp_path, ppo.MODEL_DIR, 5, 1)
    state = json.loads((tmp_path / "progress.json").read_text())
    assert not state["complete"] and "6" not in state["passed"]
    assert len(state["passed"]) == 5
    ppo.run(tmp_path, ppo.MODEL_DIR, 1, 1)
    assert json.loads((tmp_path / "stage6.json").read_text())["trial"] == 6


def test_ppo_seed_pool(tmp_path):
    from trust_issues.train_rl import evaluate

    ppo.initialize(tmp_path, ppo.MODEL_DIR)
    with pytest.raises(ValueError, match="outside the training"):
        evaluate(4, tmp_path, 3049999, 1)
