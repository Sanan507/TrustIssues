from types import SimpleNamespace as NS

import pytest

from trust_issues.ai.climber import Climber, region
from trust_issues.ai.ledge import control
from trust_issues.tune_climbs import DEFAULTS, fit_routes, improves, rank


def test_paired_clears():
    old = [dict(seed=3, clear=0, section=6, ticks=700, region="other")]
    new = [dict(seed=3, clear=1, section=5, ticks=710, region="other")]
    assert rank(new) > rank(old)
    assert improves(old, new)
    assert not improves(old, old)
    assert fit_routes(old, new) == dict(other="ledge", low_stairs="neural", long_landing="neural")
    with pytest.raises(ValueError):
        improves(old, [dict(new[0], seed=4)])
    with pytest.raises(ValueError):
        improves(old * 2, new * 2)


def test_geometry_and_reset():
    platform = (NS(x=160, right=240, y=360), type("TrapPlatform", (), {})())
    stair = (NS(y=490), type("TrapStairs", (), {})())
    assert region([platform]) == "long_landing"
    assert region([platform, stair]) == "low_stairs"
    bot = Climber({})
    bot.route = "ledge"
    bot.reset()
    assert bot.route is None and bot.region is None


@pytest.mark.parametrize("x,jump", [(930, False), (913, True)])
def test_mirrored_upper_takeoff(x, jump):
    player = NS(
        spawn_position=NS(x=1180),
        position=NS(x=x, y=280),
        velocity=NS(x=-100, y=0),
        on_floor=True,
        _dash_timer=0,
        _dash_cooldown_timer=0,
    )
    bot = Climber(dict(climb=DEFAULTS[6]))
    inputs = control(bot, player, 1 / 60, [], [], None)
    assert inputs["move"] == -1
    assert inputs["jump_pressed"] is jump
    assert bot.section == 5


def test_brakes_before_opening_gap():
    player = NS(
        spawn_position=NS(x=100),
        position=NS(x=840, y=535),
        velocity=NS(x=210, y=90),
        on_floor=False,
        _coyote_timer=0,
        _dash_timer=0,
        _dash_cooldown_timer=0,
    )
    bot = Climber(dict(climb=DEFAULTS[4]))
    inputs = control(bot, player, 1 / 60, [], [], None)
    assert inputs["move"] == -1 and inputs["dash_pressed"]
