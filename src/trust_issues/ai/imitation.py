"""Observations and action encoding for independent climb imitation."""

import numpy as np


def observe(p, spikes, solids, portal):
    pos = p.position
    x, y = pos.x, pos.y
    values = [
        x,
        y,
        p.velocity.x,
        p.velocity.y,
        p.on_floor,
        p._coyote_timer,
        p._dash_timer,
        p._dash_cooldown_timer,
        p._jump_buffer_timer,
        portal.center.x,
        portal.center.y,
    ]
    for kind in ("spike", "TrapWall", "TrapFloor", "TrapPlatform", "TrapStairs"):
        if kind == "spike":
            objects = [(s.hurt_rect, int(s.is_lethal)) for s in spikes if s.visible]
        else:
            objects = [(r, 0) for r, o in solids if o is not None and type(o).__name__ == kind]
        for side in (-1, 1):
            a = []
            for r, state in objects:
                dx, dy = r.center.x - x, r.center.y - y + 23
                if dx * side >= -12 and abs(dx) < 270 and abs(dy) < 144:
                    a.append((abs(dx) + abs(dy) * 1.6, dx, dy, r.w, r.h, state))
            values.extend(min(a)[1:] if a else (0, 0, 0, 0, 0))
    return values


def encode(a):
    return (
        int(a["move"])
        + 1
        + 3 * int(a["jump_pressed"])
        + 6 * int(a["dash_pressed"])
        + 12 * int(a["jump_released"])
    )


def decode(k):
    return dict(
        move=k % 3 - 1,
        jump_pressed=bool(k // 3 % 2),
        dash_pressed=bool(k // 6 % 2),
        jump_released=bool(k // 12),
    )


class RadialActor:
    """Locally connected Gaussian RBF classifier with recurrent hidden activation.

    Demonstrated feature vectors initialize the centers. A supervised one-hot
    output column links each center to its teacher's joint action. Recurrence
    biases the next center in a motion, without crossing episode boundaries.
    """

    @classmethod
    def fit(cls, files, path, gain=1.3, memory=1.8):
        records = [np.load(f) for f in files]
        ends = np.cumsum([len(r) for r in records]) - 1
        data = np.concatenate(records)
        scale = np.array(
            [1 / 6, 1 / 6, 1 / 100, 1 / 90, 1.5, 12, 30, 6, 10, 1 / 60, 1 / 55]
            + [gain * v for v in (1 / 42, 1 / 35, 1 / 55, 1 / 55, 0.4)] * 10,
            dtype=np.float32,
        )
        temp = path.with_suffix(".tmp.npz")
        np.savez(
            temp,
            centers=cls.project(data[:, :-1], scale),
            outputs=data[:, -1].astype(np.uint8),
            ends=ends,
            scale=scale,
            memory=memory,
        )
        temp.replace(path)

    @staticmethod
    def project(obs, scale):
        a = obs * scale
        objects = a[..., 11:].reshape(*a.shape[:-1], 10, 5)
        raw = obs[..., 11:].reshape(*a.shape[:-1], 10, 5)
        objects *= np.maximum(0.08, 1 - np.abs(raw[..., 0:1]) / 280) * np.maximum(
            0.12, 1 - np.abs(raw[..., 1:2]) / 150
        )
        return a

    def __init__(self, path):
        with np.load(path) as model:
            self.scale = model["scale"]
            self.centers = model["centers"]
            self.outputs = model["outputs"]
            self.memory = float(model["memory"])
            self.ends = set(model["ends"].tolist())
        self.groups = {}
        coords = np.floor(self.centers[:, :2] / self.scale[:2] / 32).astype(int)
        for j, (x, y) in enumerate(coords):
            self.groups.setdefault((x, y), []).append(j)
        self.cache = {}
        self.reset()

    def reset(self):
        self.prev = -2
        self.status_text = "Neural imitation"
        self.stall = 0
        self.last = 1
        self.anchor = None

    def act(self, obs):
        x, y = int(obs[0] // 32), int(obs[1] // 32)
        key = x, y
        if key not in self.cache:
            ids = [
                i
                for a in range(x - 1, x + 2)
                for b in range(y - 1, y + 2)
                for i in self.groups.get((a, b), ())
            ]
            idx = np.array(ids, dtype=int) if ids else np.arange(len(self.outputs))
            self.cache[key] = idx, self.centers[idx, :9].copy()
        idx, body = self.cache[key]
        inputs = self.project(np.array(obs, dtype=np.float32), self.scale)
        delta = body - inputs[:9]
        d = np.einsum("ij,ij->i", delta, delta)
        if self.prev not in self.ends:
            d[idx == self.prev + 1] -= self.memory
        # Adaptation suppresses repeated firing during a stall. No scripted
        # replacement action. All output votes still come from teacher labels.
        if self.anchor is None or (obs[0] - self.anchor[0]) ** 2 + (obs[1] - self.anchor[1]) ** 2 > 400:
            self.anchor = obs[:2]
            self.stall = 0
        self.stall += 1
        if self.stall > 15:
            d[self.outputs[idx] == self.last] += min(100, self.stall - 15)
        # The omitted terms are nonnegative. Bound the full distance with
        # one evaluated center and drop units with negligible activation.
        base = d.argmin()
        residual = self.centers[idx[base], 9:] - inputs[9:]
        keep = d <= d[base] + residual @ residual + 2
        idx = idx[keep]
        delta = self.centers[idx, 9:] - inputs[9:]
        d = d[keep] + np.einsum("ij,ij->i", delta, delta)
        j = d.argmin()
        self.prev = int(idx[j])
        firing = np.exp((d[j] - d) * 25.0)
        votes = np.bincount(self.outputs[idx], weights=firing, minlength=24)
        self.last = int(votes.argmax())
        return decode(self.last)

    def compute_controls(self, player, dt, cells, spikes, *args, solids, portal):
        return self.act(observe(player, spikes, solids, portal))


# Joint action chunks share a representation but have separate time heads.
CHUNK = 9
SCALE = np.array(
    [1 / 640, 1 / 300, 1 / 305, 1 / 450, 1, 8, 8, 1.5, 8, 1 / 640, 1 / 300]
    + [1 / 180, 1 / 90, 1 / 60, 1 / 60, 1] * 10,
    np.float32,
)
BINS = np.arange(0, 1300, 40, dtype=np.float32)


def features(a):
    z = a * SCALE
    x = a[..., 0:1]
    y = a[..., 1:2]
    objects = a[..., 11:].reshape(*a.shape[:-1], 10, 5)
    dx = objects[..., 0]
    dy = objects[..., 1]
    live = objects[..., 2] > 0
    return np.concatenate(
        [
            z,
            np.maximum(0, 1 - np.abs(x - BINS) / 80),
            np.maximum(0, 1 - np.abs(y - BINS[:17]) / 50),
            np.sin(a[..., :2] * 0.05),
            np.cos(a[..., :2] * 0.05),
            live,
            live * np.tanh(dx / 32),
            live * np.tanh(dy / 32),
            live * np.exp(-(((dy - 23) / 22) ** 2)),
            live * np.exp(-(((dy + 23) / 22) ** 2)),
            a[..., 6:8] < 0.017,
            a[..., 5:6] > 0.017,
        ],
        axis=-1,
    ).astype(np.float32)


class Actor:
    def __init__(self, path, interval=3):
        with np.load(path) as model:
            self.layers = [(model[f"w{i}"], model[f"b{i}"]) for i in range(4)]
        self.interval = interval
        self.reset()

    def reset(self):
        self.pending = []
        self.status_text = "Imitation network"

    def act(self, obs):
        if not self.pending:
            x = features(np.asarray(obs, dtype=np.float32))
            for w, b in self.layers[:-1]:
                x = w @ x + b
                x = x / (1 + np.exp(-np.clip(x, -50, 50)))
            w, b = self.layers[-1]
            logits = (w @ x + b).reshape(CHUNK, 24)
            self.pending = logits[: self.interval].argmax(axis=1).tolist()
        return decode(self.pending.pop(0))

    def compute_controls(self, player, dt, cells, spikes, *args, solids, portal):
        return self.act(observe(player, spikes, solids, portal))


def load_student(level):
    """Load the selected neural checkpoint. Never substitute another controller."""
    import json
    from pathlib import Path

    root = Path("rl_runs/imitation")
    status = root / f"progress{level}.json"
    record = json.loads(status.read_text()) if status.exists() else {}
    tag = record.get("best") or "r1"
    return RadialActor(root / f"{tag}{level}.npz")
