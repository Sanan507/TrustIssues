import json
import random
from types import SimpleNamespace

import pytest

from trust_issues import league
from trust_issues.ai.motion_planner import MotionPlanner
from trust_issues.ai.rl_policy import RLPolicy
from trust_issues.ai.vision import INPUTS, expand, scan
from trust_issues.math_utils import RectF, Vec2
from trust_issues.train_rl import LandingReward, rollout


def test_left_right_perception():
    def mirrored(sign):
        player = SimpleNamespace(position=Vec2(400, 600), gravity_dir=1)
        floor = RectF(400 + sign * 240 - 20, 600, 40, 40)
        spike = SimpleNamespace(
            visible=True,
            state="TELEGRAPH",
            is_lethal=False,
            hurt_rect=RectF(400 + sign * 100 - 10, 586, 20, 13),
        )
        base = [0.0] * 38
        base[30] = sign * 100 / 320
        return scan(player, [(floor, None)], [spike], base, sign)

    features = mirrored(1)
    assert features[:-2] == mirrored(-1)[:-2]
    assert features[-2] == 1 and mirrored(-1)[-2] == -1
    assert len(features) == INPUTS + 1
    assert features[48] == 1 and features[8] == 0
    assert features[-8:-2] == [1, 1 - 90 / 320, 0, 0, 0, 0]


def test_require_support_without_farming_rewards():
    score = LandingReward(Vec2(100, 600))
    high = Vec2(200, 520)
    assert score.update(high, False) == 0
    assert score.update(high, True) == score.update(high, True) == 0
    assert score.update(high, False) == 0
    for _ in range(3):
        score.update(high, True)
    assert score.best == 680
    for _ in range(6):
        score.update(Vec2(1180, 600), True)
    assert score.best == 680


@pytest.mark.parametrize("level", [1, 4, 6])
def test_upgrade_starts_with_same_actions(level, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Planner was called")

    monkeypatch.setattr(MotionPlanner, "__init__", forbidden)
    monkeypatch.setattr(MotionPlanner, "_search", forbidden)
    parent = RLPolicy.load(level).weights
    weights = expand(parent, random.Random(2))
    old, new = [], []
    a = rollout(level, 82004, parent, training=False, trace=old)
    b = rollout(level, 82004, weights, training=False, trace=new)
    assert a[1:] == b[1:]
    assert [x for _, x in old] == [x for _, x in new]
    assert len(new[0][0][0]) == 38 + INPUTS + 1


def test_rotation_and_resume(tmp_path, monkeypatch):
    def fake(level, seed, weights, **kwargs):
        return 0, 10, False

    monkeypatch.setattr(league, "rollout", fake)
    record = league.search(4, tmp_path, None, 1, {}, True)
    assert len(set(record["seeds"])) == 20
    record["refresh"] = 1
    (tmp_path / "stage4.json").write_text(json.dumps(record))
    new = league.search(4, tmp_path, None, 1, {}, True)
    assert new["epoch"] == 1 and new["trial"] == 2
    assert len(set(new["seeds"]).intersection(record["seeds"])) == 4
    assert len({s for i in range(625) for s in league.layouts(4, i, [])}) == 10000
    assert not league.ready({"scores": [(0, 10, True)] * 17 + [(0, 1, False)] * 3})
