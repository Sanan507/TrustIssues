"""Warm up on bare platforms using the real player physics before adding trap agents."""

import random
from functools import lru_cache

from .ai.rl_policy import RLPolicy
from .config import FIXED_DT
from .entities import ExitPortal, PlayerExplorer
from .level_loader import load_level_data
from .math_utils import RectF, Vec2


@lru_cache
def geometry(level):
    data = load_level_data(level)
    solids = [(RectF(c * 40, r * 40, 40, 40), None) for c, r in set(map(tuple, data["solid_cells"]))]
    buckets = {}
    for body in solids:
        rect = body[0]
        for i in range(int((rect.left - 30) // 80), int((rect.right + 30) // 80) + 1):
            for j in range(int((rect.top - 20) // 80), int((rect.bottom + 70) // 80) + 1):
                buckets.setdefault((i, j), []).append(body)
    return data, solids, buckets


def practice(level, weights):
    data, solids, buckets = geometry(level)
    spawn = Vec2(*data["player_spawn"])
    player = PlayerExplorer(spawn)
    target = data["portals"][0]
    portal = ExitPortal(
        Vec2(*target["pos"]), dodge_once=target["dodge_once"], dodge_offset=Vec2(*target["dodge_offset"])
    )
    policy = RLPolicy(weights)
    best = last = 0
    landings = {}
    for tick in range(720):
        p = player.position
        nearby = buckets.get((int(p.x // 80), int(p.y // 80)), [])
        cmd = policy.compute_controls(
            player, FIXED_DT, (), (), (), (), (), (), (), solids=solids, portal=portal.hitbox
        )
        player.physics_step(FIXED_DT, cmd["move"], cmd["jump_pressed"], False, cmd["dash_pressed"], nearby)
        portal.update(FIXED_DT)
        if portal.check_enter(player.aabb, player.is_dead):
            return 5000 - tick
        if player.position.y > 700 or tick - last > 112:
            break
        if player.on_floor:
            x, y = player.position.as_int_tuple()
            start = landings.setdefault(y, x)
            score = (spawn.y - y) * 9 + abs(x - start) * 0.5 + 0.1 * abs(x - spawn.x)
            if score > best:
                best, last = score, tick
    return best - tick * 0.05


def direction_bias(rng):
    sign = rng.choice((-1, 1))
    return [
        sign * 2,
        -sign * 2,
        -1,
        sign * 2 + 1,
        -sign * 2 + 1,
        sign * 2 + rng.uniform(-2, 1),
        -sign * 2 + rng.uniform(-2, 1),
    ]


def explore(rng):
    from .train_rl import initial

    first, last = initial(rng)
    # Random biases conditioned on the height of the most recent landing.
    memory = [direction_bias(rng) for _ in range(18)]
    return [first, last, memory]


def evolve(level, count, seed):
    from .train_rl import mutate

    rng = random.Random(seed)
    elite = []
    best = -1e9
    for i in range(count):
        if len(elite) < 8 or rng.random() < 0.12:
            weights = explore(rng)
        else:
            parent = rng.choice(elite)[1]
            if rng.random() < 0.5:
                weights = mutate(parent, rng)
            else:
                memory = [row if rng.random() < 0.8 else direction_bias(rng) for row in parent[2]]
                weights = [parent[0], parent[1], memory]
        score = practice(level, weights)
        if any(old == score for old, _ in elite):
            continue
        elite.append((score, weights))
        elite.sort(key=lambda x: -x[0])
        del elite[8:]
        if score > best:
            best = score
            print(f"Practice stage={level} trial={i+1} reward={score:.1f}", flush=True)
            if best > 4200:
                break
    return elite[0][1]
