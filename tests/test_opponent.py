import random

from trust_issues.ai.adaptive_ai_brain import sanitize_ai_memory
from trust_issues.ai.opponent import Opponent, clean_opponent
from trust_issues.ai.trap_team import KINDS, Bid, Observation, TrapTeam, clean_team
from trust_issues.app import TrustIssuesApp
from trust_issues.director import TrapDirector
from trust_issues.entities import TrapFloor, TrapSpike
from trust_issues.game_state import GameState
from trust_issues.math_utils import Vec2
from trust_issues.storage import LocalStorage


def test_first_response_only_and_censored_warnings():
    ai = Opponent(None)
    ai.warning("hole", 0)
    ai.respond("dash", 0.03)
    ai.respond("jump", 0.2)
    ai.respond("dash", 0.25)
    ai.warning("wall", 1)
    ai.warning("spike", 1.3)
    ai.respond("dash", 2.2)
    assert ai.data["hole"] == [1, 0, 0]
    assert ai.data["wall"] == [0, 0, 0]
    assert ai.data["spike"] == [0, 0, 1]


def test_bandit_explores_and_learns_per_context():
    raw = {"hole": [5, 0, 0], "jump": [[10, 1], [10, 9], [10, 0], [0, 0]]}
    ai = Opponent(raw)
    assert ai.style == "jump"
    assert ai.choose(range(4), 1) == 3
    assert ai.choose([0, 1, 2], 0) == 1
    ai.warning("hole", 0)
    assert ai.finish(0.9, True, False)["jump"][1] == [11, 10]
    ai = Opponent(raw)
    ai.choose([0, 1, 2], 0)
    ai.warning("hole", 0)
    assert ai.finish(0.9, False, True)["jump"][1] == [11, 9]
    assert raw["jump"][1] == [10, 9]
    ai = Opponent({"wall": [0, 4, 0], "jump": raw["jump"]})
    assert ai.choose([0, 1, 2], 0) == 0
    ai.warning("wall", 0)
    assert ai.finish(0.3, False, False)["dash"][0] == [0, 0]


def test_learned_decoy_and_assist_keep_fairness():
    team = TrapTeam(clean_team(None))
    team.opponent = Opponent({"hole": [4, 0, 0]})
    hole = TrapFloor()
    hole.position = Vec2(180, 620)
    hole.role = "decoy"
    spike = TrapSpike()
    spike.position = Vec2(280, 600)
    spike.role = "followup"
    spike.group_id = hole.group_id = "pair"

    def vote(now, verified=True):
        view = Observation(
            now,
            Vec2(180, 600),
            Vec2(250, 0),
            Vec2(200, 600),
            spike.position if now else None,
            bool(now),
            0,
            0,
            1,
        )
        return team.decide(
            dict.fromkeys(KINDS, view), {"hole": [hole], "spike": [spike], "wall": []}, verified
        )

    assert vote(0, False) is None
    lead = vote(0.1)
    assert lead and lead.tactic == "bait" and lead.warning >= 0.30
    team.commit(0.1, lead)
    response = vote(0.5)
    assert response and response.tactic == "assist" and response.partner.sender == "hole"
    team.commit(0.5, response)
    assert vote(0.74) is None
    assert team.finish(0.82, spike)
    assert not team.finish(0.83, spike)


def test_memory_is_bounded_and_legacy_saves_survive():
    assert clean_opponent({"wall": [True, -4, 999], "mixed": [[42, 100]] * 4})["wall"] == [0, 0, 64]
    assert "opponent" not in sanitize_ai_memory({"2": {}})["2"]
    assert sanitize_ai_memory({"2": {"opponent": None}})["2"]["opponent"] == clean_opponent(None)


def test_save_reload_bot_switch_and_headless(tmp_path):
    path = tmp_path / "user.json"
    app = TrustIssuesApp(headless=True, storage=LocalStorage(path))
    state = app.game_state
    state.begin_level(3)

    def create():
        return TrapDirector(3, state, app.audio, app.assets, random.Random(103))

    assert create().team.opponent is None
    # Enable the interactive director without starting a display.
    app.assets.headless = False
    d = create()
    trap = TrapSpike()
    trap.position = Vec2(200, 600)
    d.team.commit(0, Bid("spike", trap, "direct", 0.8, "test"))
    d._sim_time = 0.2
    d._on_player_jump_fx(Vec2(100, 600), 1)
    d._death_source = trap
    d._finish_team(cleared=False)
    state.save_ai_memory()
    saved = GameState(storage=LocalStorage(path)).ai_memory["3"]["opponent"]
    assert saved["spike"] == [1, 0, 0]
    assert sum(hits for _, hits in saved["mixed"]) == 1
    d = create()
    d.team.commit(0, Bid("spike", trap, "direct", 0.8, "test"))
    d.on_bot_player_toggled(True)
    d.on_bot_player_toggled(False)
    d._finish_team(cleared=True)
    assert state.ai_memory["3"]["opponent"] == saved
    state.set_bot_player_enabled(True)
    assert create().team.opponent is None
