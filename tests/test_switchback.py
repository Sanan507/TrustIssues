"""Planner regressions for the mirrored climbing stages."""

import pytest

from trust_issues.ai.bot_player import BotPlayer
from trust_issues.ai.motion_planner import Switchback
from trust_issues.math_utils import RectF, Vec2


@pytest.mark.parametrize("mirror", [False, True])
def test_planner_follows_permanent_turns(mirror):
    def x(value):
        return 1280 - value if mirror else value

    def tile(col, y):
        return RectF(x(col * 40 + 20) - 20, y, 40, 40)

    spawn = Vec2(x(100), 600)
    goal = RectF(x(1140) - 20, 180, 40, 60)
    runs = [(600, 1, 21), (520, 22, 26), (440, 27, 31), (360, 10, 25), (280, 5, 9), (240, 10, 31)]
    solids = [(tile(c, y), None) for y, start, end in runs for c in range(start, end)]
    route = Switchback.from_solids(solids, spawn, goal)
    assert route is not None
    # A temporary stair must not change which way the bot crosses the middle floor.
    assert route == Switchback.from_solids(solids + [(tile(12, 440), object())], spawn, goal)
    path = [
        (100, 600),
        (780, 600),
        (980, 520),
        (1100, 440),
        (940, 360),
        (480, 360),
        (340, 280),
        (440, 240),
        (1020, 240),
    ]
    costs = [route.cost(Vec2(x(px), py), goal) for px, py in path]
    assert all(a > b for a, b in zip(costs, costs[1:]))
    assert route.cost(Vec2(x(850), 420), goal) > route.cost(Vec2(x(850), 360), goal)


def test_reset_forgets_climb_and_flat_map_has_no_switchback():
    assert Switchback.from_solids([], Vec2(100, 600), RectF(1100, 180, 40, 60)) is None
    bot = BotPlayer()
    bot.planner.climb = Switchback(1, 1100, 340, 360, 240)
    bot.reset()
    assert bot.planner.climb is None
