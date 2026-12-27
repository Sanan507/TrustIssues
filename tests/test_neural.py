"""The hybrid controller is opt-in and never needs a player's save data."""

from types import SimpleNamespace

from trust_issues.ai.motion_planner import MotionPlanner, Step
from trust_issues.ai.neural import ACTIONS, NeuralRunner, forward
from trust_issues.app import TrustIssuesApp
from trust_issues.entities import TrapFloor, TrapSpike
from trust_issues.math_utils import RectF, Vec2
from trust_issues.storage import LocalStorage
from trust_issues.train import fit


def test_hybrid_policy_loaded_only_on_supported_stages():
    app = TrustIssuesApp(headless=True, start_level=1, neural_bot=True, storage=LocalStorage(persist=False))
    assert app.game_state.bot_player_enabled
    director = app.director
    planner = director.bot_player.planner
    assert planner.policy is not None
    prefs = planner.policy.preferences(
        director.player, director._collect_solid_rects(), director.exit_portals[0].hitbox
    )
    assert set(prefs) == set(ACTIONS)
    assert abs(sum(prefs.values()) - 1.0) < 1e-8
    app.step(1 / 60)
    app.load_level(4, use_shatter=False)
    assert app.director.bot_player.planner.policy is None


def test_warning_interrupts_queued_actions():
    policy = NeuralRunner.load()
    floor, spike = TrapFloor(), TrapSpike()
    policy.spikes = [spike]
    solids = [(RectF(0, 0, 40, 40), floor)]
    assert policy.alerts(solids) == ()
    planner = MotionPlanner()
    planner.policy = policy
    player = SimpleNamespace(position=Vec2(), gravity_dir=1)
    planner.goal = RectF(50, 50, 10, 10)
    planner.steps.append(Step(player.position, 1, False, False, False))
    planner._search = lambda *args: []
    floor.trigger()
    assert planner.next_step(player, 1 / 60, solids, [], planner.goal, []) is None
    assert policy.crumbling(floor)
    warning = policy.alerts(solids)
    assert warning
    spike.trigger()
    assert policy.alerts(solids) != warning
    assert not policy.crumbling(SimpleNamespace(state="TELEGRAPH"))


def test_training_learns_distinct_actions():
    samples = [([1.0, 1.0], 0), ([-1.0, 1.0], 1)] * 8
    weights = fit(samples, 12, 17)
    for inputs, label in samples:
        _, scores = forward(weights, inputs)
        assert scores.index(max(scores)) == label
