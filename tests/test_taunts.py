from types import SimpleNamespace

import pytest

from trust_issues.entities import AgentType, PlayerExplorer, TrapAgent
from trust_issues.math_utils import RectF, Vec2
from trust_issues.taunts import LINES, Banter, LineDeck


@pytest.fixture
def scene():
    agents = [TrapAgent(k, k.name, Vec2(400, 300)) for k in AgentType]
    player = PlayerExplorer(Vec2(100, 600))
    player.on_floor = True
    return Banter(agents, LineDeck()), player


def test_shuffle_cycles():
    deck = LineDeck()
    for key, lines in LINES.items():
        last = None
        for _ in range(4):
            cycle = [deck.draw(key) for _ in lines]
            assert cycle[0] != last
            assert len(set(cycle)) == len(lines)
            last = cycle[-1]


def test_wall_vs_dash_and_interruption(scene):
    b, player = scene
    wall = SimpleNamespace(visible=True, solid_rect=RectF(110, 520, 40, 80))
    b.observe(player, 1, 0.1, 1, [], [], [wall])
    assert not b.used
    b.observe(player, 1.1, 0.1, 1, [], [], [wall])
    assert b.used == {"wall"}
    assert not b.say("gear", 1.2, AgentType.HOLE)
    assert not b.say("wall", 5, AgentType.WALL)
    b.reset_attempt()
    b.dash_until = 6
    b.observe(player, 5.5, 0.01, 1, [], [], [wall])
    assert b.used == {"dash_wall"}
    spike = b.agents[AgentType.SPIKE]
    assert b.death("spike", 5.6, spike) in LINES["spike"]
    assert [a for a in b.agents if a.speech_bubble.visible] == [spike]
    b.reset_attempt()
    assert b.death("spike", 8, spike) in LINES["repeat"]


def test_gap_requires_landing_over_missing_ground(scene):
    b, player = scene
    floor = [(RectF(0, 600, 500, 40), None)]
    b.jump(Vec2(20, 600), 1)
    b.observe(player, 1, 0.1, 1, floor, [], [])
    assert not b.used
    b.jump(player.position, 1)
    player.position = Vec2(240, 600)
    player.on_floor = False
    broken = [(RectF(0, 600, 140, 40), None), (RectF(200, 600, 300, 40), None)]
    b.observe(player, 2, 0.1, 1, broken, [], [])
    assert not b.used
    player.on_floor = True
    b.observe(player, 3, 0.1, 1, broken, [], [])
    assert b.used == {"gap"}


def test_dodge_requires_passing_live_hazard(scene):
    b, player = scene

    class Spike:
        visible = True
        state = "EXTENDED"
        hurt_rect = RectF(80, 586, 40, 14)

    spike = Spike()
    player.position = Vec2(100, 520)
    b.observe(player, 1, 0.05, 1, [], [spike], [])
    assert not b.used
    player.position = Vec2(140, 520)
    b.observe(player, 1.1, 0.05, 1, [], [spike], [])
    assert b.used == {"dodge"}


def test_idle_once_and_session_memory(scene):
    b, player = scene
    for t in range(1, 10):
        b.observe(player, t, 1, 0, [], [], [])
    assert len(b.deck.bags["idle"]) == len(LINES["idle"]) - 1
    again = Banter(b.agents, b.deck)
    assert again.say("idle", 1, AgentType.WALL) in LINES["idle"]
    assert len(b.deck.bags["idle"]) == len(LINES["idle"]) - 2


def test_rewind_keeps_only_the_responsible_agent_and_line():
    import random

    from trust_issues.assets import AssetManager
    from trust_issues.audio import AudioManager
    from trust_issues.director import TrapDirector
    from trust_issues.game_state import GameState
    from trust_issues.storage import LocalStorage

    audio = AudioManager(headless=True)
    state = GameState(storage=LocalStorage(persist=False), audio=audio)
    director = TrapDirector(1, state, audio, AssetManager(headless=True), random.Random(7))
    director.on_respawn = lambda rebuild: rebuild()
    for event in ("pit", "repeat"):
        director.player.die("pit")
        visible = [a for a in director.agents if a.speech_bubble.visible]
        assert len(visible) == 1 and visible[0].agent_type == AgentType.HOLE
        assert visible[0].speech_bubble.text in LINES[event]
        assert not director.player.is_dead
    director._on_portal_cleared(director.exit_portals[0])
    assert director.last_cleared_portal_pos is not None
