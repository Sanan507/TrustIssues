"""Behavioral tests for placement, coordination and bounded team learning."""

from __future__ import annotations

from dataclasses import replace

from trust_issues.ai.adaptive_ai_brain import sanitize_ai_memory
from trust_issues.ai.trap_team import KINDS, Observation, TrapTeam, clean_team
from trust_issues.entities import TrapFloor, TrapSpike, TrapWall
from trust_issues.math_utils import Vec2


def _view(now: float = 0.0) -> Observation:
    return Observation(now, Vec2(180, 600), Vec2(250, 0), Vec2(200, 600), None, False, 0, 0, 1)


def _vote(team, time, *, verified=True, hole=None, spike=None, wall=None):
    traps = {"hole": hole or [], "spike": spike or [], "wall": wall or []}
    return team.decide({kind: _view(time) for kind in KINDS}, traps, verified)


def test_auction_uses_best_site_per_agent_and_remembers_landings() -> None:
    team = TrapTeam(clean_team(None))
    near, far = {"pos": Vec2(240, 600)}, {"pos": Vec2(500, 600)}
    options = {"wall": [(0.42, near)], "hole": [(0.30, near), (0.29, far)]}
    assert team.rank_sites(_view(), options)[0] == ("wall", near)
    for _ in range(3):
        team.observe("landings", far["pos"])
    assert team.rank_sites(_view(), options)[0] == ("hole", far)
    assert len(team.snapshot()["sites"]) == 2
    assert team.snapshot()["profile"] == (0, 0, 3)


def test_spike_intercepts_predicted_landing_and_ignores_scripted_traps() -> None:
    team = TrapTeam(clean_team(None))
    first, second = TrapSpike(), TrapSpike()
    first.position, second.position = Vec2(180, 600), Vec2(260, 600)
    obs = replace(_view(), airborne=True, landing=second.position)
    bid = team.decide({k: obs for k in KINDS}, {"hole": [], "spike": [first, second], "wall": []}, True)
    assert bid and bid.trap is second and bid.reason == "Intercept landing"
    assert first.state == second.state == "RETRACTED"
    first.role, second.always_extended = "button", True
    assert _vote(team, 0.1, spike=[first, second]) is None


def test_cooperation_requires_live_matching_signal_and_credits_both_agents() -> None:
    team = TrapTeam(clean_team(None))
    hole, spike = TrapFloor(), TrapSpike()
    hole.position, spike.position = Vec2(180, 620), Vec2(280, 600)
    hole.group_id = spike.group_id = "pair"
    spike.role = "followup"
    assert _vote(team, 0, spike=[spike]) is None
    lead = _vote(team, 0.1, hole=[hole])
    assert lead and lead.kind == "hole"
    team.commit(0.1, lead)
    spike.group_id = "other"
    assert _vote(team, 0.4, spike=[spike]) is None
    spike.group_id = "pair"
    support = _vote(team, 0.5, spike=[spike])
    assert support and support.partner and support.partner.sender == "hole"
    team.commit(0.5, support)
    team.finish(0.9, spike)
    team.finish(1.0, spike)
    assert team.memory["spike"]["assist"] == [1, 2]
    assert team.memory["hole"]["direct"] == [1, 1]
    team.begin_attempt(team.memory)
    assert _vote(team, 0.6, spike=[spike]) is None
    team.commit(1, lead)
    assert _vote(team, 2.5, spike=[spike]) is None


def test_auction_vetoes_overlap_and_limits_bursts() -> None:
    team = TrapTeam(clean_team(None))
    spike, wall, hole = TrapSpike(), TrapWall(), TrapFloor()
    spike.position = wall.position = hole.position = Vec2(200, 600)
    spike.telegraph_time = 0.1
    assert _vote(team, 0, verified=False, spike=[spike]) is None
    assert team.last_veto == "No verified route"
    bid = _vote(team, 0.1, spike=[spike], hole=[hole])
    assert bid and bid.kind == "spike" and bid.warning >= 0.2
    team.commit(0.1, bid)
    assert _vote(team, 0.35, wall=[wall]) is None
    assert team.last_veto == "Overlapping warnings"
    wall.position = Vec2(300, 600)
    other = _vote(team, 0.42, wall=[wall])
    assert other
    team.commit(0.42, other)
    assert _vote(team, 0.68, hole=[hole]) is None
    assert team.last_veto == "Two attacks in 650 ms"
    assert _vote(team, 0.8, hole=[hole])


def test_decoy_warning_and_stale_trap_credit() -> None:
    team = TrapTeam(clean_team(None))
    spike = TrapSpike()
    spike.position = Vec2(200, 600)
    spike.role = "decoy"
    bid = _vote(team, 0, spike=[spike])
    assert bid and bid.warning > spike.telegraph_time
    team.commit(0, bid)
    spike.position = Vec2(400, 600)
    team.finish(0.5, spike)
    assert team.memory["spike"]["bait"] == [1, 0]


def test_team_memory_round_trip_and_old_saves() -> None:
    mem = clean_team({"cells": [1], "jumps": True, "wall": {"assist": [2, 500]}})
    assert not any(mem["cells"]) and mem["jumps"] == 0
    assert mem["wall"]["assist"] == [2, 4]
    saved = sanitize_ai_memory({"1": {"team": mem}, "2": {"total_attempts": 7}})
    assert saved["1"]["team"] == mem
    assert saved["2"]["team"] == clean_team(None)
    assert saved["2"]["total_attempts"] == 7
