from trust_issues.ai.climber import Climber, choose
from trust_issues.ai.rl_policy import RLPolicy
from trust_issues.league import write
from trust_issues.skill_train import learn


def test_layout_can_override_global_skill():
    stats = {"0": {"0": [10, 8], "1": [10, 2]}, "0:stairs": {"1": [20, 20]}}
    assert choose(stats, 0, "stairs", 2) == 1
    assert choose(stats, 0, "other", 2) == 0


def test_credit_for_progress_only_once_per_skill():
    r = dict(stats={}, episodes=0)
    learn(r, (0, "layout", [(0, 1), (1, 2), (0, 1)]))
    assert r["stats"]["0"]["1"] == [1, 0.6]
    assert r["stats"]["1"]["2"] == [1, 0.0]
    learn(r, (1, "layout", [(5, 1)]))
    assert r["stats"]["5"]["1"] == [1, 1.0]


def test_skill_checkpoint_load(tmp_path):
    write(tmp_path / "stage4.json", dict(algorithm="skill_bandit", level=4))
    assert isinstance(RLPolicy.load(4, tmp_path), Climber)


def test_openers_preserve_existing_skill_indices():
    from trust_issues.skill_train import add_openers

    record = {"options": [[["old", 0]]]}
    add_openers(record)
    add_openers(record)
    assert record["options"][0][0] == ["old", 0]
    assert len(record["options"][0]) == 4
