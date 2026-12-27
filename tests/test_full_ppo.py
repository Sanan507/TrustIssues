"""End-to-end training is optional for players and CI without the training extra."""

import json
import random

import pytest

from trust_issues import ppo
from trust_issues.ai.motion_planner import MotionPlanner

torch = pytest.importorskip("torch")


def test_full_network_conversion_and_resume(tmp_path, monkeypatch):
    from trust_issues.full_ppo import ActorCritic, update

    def forbidden(*args, **kwargs):
        pytest.fail("PPO attempted to use the planner")

    monkeypatch.setattr(MotionPlanner, "__init__", forbidden)
    ppo.initialize(tmp_path, ppo.MODEL_DIR, True)
    path = tmp_path / "stage4.json"
    r = json.loads(path.read_text())
    steps, _ = ppo.collect(4, 82004, r["weights"], r["critic"], random.Random(123))
    model = ActorCritic(r)
    logits, values = model(
        torch.tensor([s.features for s in steps], dtype=torch.float64),
        torch.tensor([s.landing for s in steps]),
        torch.tensor([s.mask for s in steps]),
    )
    for i, step in enumerate(steps):
        assert logits[i].softmax(-1)[step.action].item() == pytest.approx(step.old, abs=1e-12)
        assert values[i].item() == pytest.approx(step.value)
    initial = r["weights"]
    update(r, steps, random.Random(123))
    assert all(old != new for old, new in zip(initial, r["weights"]))
    assert any(r["critic"])
    resumed = json.loads(json.dumps(r, allow_nan=False))
    steps, _ = ppo.collect(4, 82005, r["weights"], r["critic"], random.Random(124))
    update(r, steps, random.Random(124))
    update(resumed, steps, random.Random(124))
    assert r == resumed
    with pytest.raises(ValueError):
        ppo.initialize(tmp_path, ppo.MODEL_DIR)


def test_all_six_train_before_validation(tmp_path, monkeypatch):
    from trust_issues import full_ppo

    levels = []
    monkeypatch.setattr(ppo, "collect", lambda *args: ([], False))
    monkeypatch.setattr(ppo, "evaluate", lambda *args: 0)
    monkeypatch.setattr(full_ppo, "update", lambda record, *args: levels.append(record["level"]))
    ppo.run(tmp_path, ppo.MODEL_DIR, 1, 1, True)
    assert sorted(levels) == list(range(1, 7))
    assert json.loads((tmp_path / "progress.json").read_text())["next_seed"] == 6000120
