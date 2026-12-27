"""Effects must be observers of the original physics and trap simulation."""

import random

import pygame
import pytest

from trust_issues.app import TrustIssuesApp
from trust_issues.director import TrapDirector
from trust_issues.storage import LocalStorage
from trust_issues.vault_fx import VaultEffects


def trace(level, enable):
    random.seed(2)
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    app.game_state.begin_level(level)
    director = TrapDirector(level, app.game_state, app.audio, app.assets, random.Random(103))
    assert director.vault_fx is None
    if enable:
        director.vault_fx = VaultEffects(app.game_state)
    player = director.player
    target = pygame.Surface((1280, 720))
    states = []
    for tick in range(215):
        director.step(1 / 60, -1 if level == 6 else 1, tick in (31, 74, 121, 165), False, tick in (46, 133))
        if enable and tick in (32, 52, 78, 114, 142, 194):
            director.vault_fx.render(target, player, director.golden_gears, director.exit_portals)
        states.append(
            (
                player.position,
                player.velocity,
                player.on_floor,
                player.is_dead,
                player.gravity_dir,
                tuple((w.state, w.position) for w in director.walls),
                tuple(f.state for f in director.floors),
                tuple(s.state for s in director.spikes),
                tuple(g.collected for g in director.golden_gears),
                director.last_cleared_portal_pos,
            )
        )
    return states, director.rng.getstate(), random.getstate()


@pytest.mark.parametrize("level", range(1, 7))
def test_effects_preserve_simulation(level):
    saved = random.getstate()
    try:
        assert trace(level, False) == trace(level, True)
    finally:
        random.setstate(saved)


def test_transition_effects():
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    fx = VaultEffects(app.game_state)
    target = pygame.Surface((1280, 720))
    fx.pit = (260, 1)
    fx.pit_frame(target, 0.18)
    assert target.get_at((260, 709)).r > 0
    fx.reset()
    target.fill("black")
    fx.pit_frame(target, 0.18)
    assert target.get_at((260, 709)).r == 0
    fx.clear = (1100, 80, -1)
    fx.exit_frame(target, 0.22)
    assert target.get_at((1100, 107)).g > 0
    assert target.get_clip() == target.get_rect()
