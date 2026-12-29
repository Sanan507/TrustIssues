"""Train the standalone imitation actor using only NumPy."""

import numpy as np

from .ai.imitation import CHUNK, features


def fit(root, level, tag, epochs=22):
    rng = np.random.default_rng(317 + level)
    paths = sorted(root.glob(f"demo{level}-*.npy")) + sorted(root.glob(f"correction{level}-*.npy"))
    xs, ys = [], []
    for path in paths:
        a = np.load(path)
        if len(a) < CHUNK:
            continue
        xs.append(a[: 1 - CHUNK, :-1])
        ys.append(np.lib.stride_tricks.sliding_window_view(a[:, -1], CHUNK))
    X = features(np.concatenate(xs))
    Y = np.concatenate(ys).astype(int)
    dims = (X.shape[1], 128, 128, 96, CHUNK * 24)
    weights = [rng.normal(0, (2 / i) ** 0.5, (i, j)).astype(np.float32) for i, j in zip(dims, dims[1:])]
    biases = [np.zeros(j, np.float32) for j in dims[1:]]
    params = weights + biases
    m = [np.zeros_like(a) for a in params]
    v = [np.zeros_like(a) for a in params]
    print(level, len(paths), X.shape, flush=True)
    step = 0
    for epoch in range(epochs):
        order = rng.permutation(len(X))
        for start in range(0, len(X), 512):
            idx = order[start : start + 512]
            x = X[idx]
            y = Y[idx].ravel()
            layers = [x]
            slopes = []
            for w, b in zip(weights[:-1], biases[:-1]):
                z = x @ w + b
                p = 1 / (1 + np.exp(-np.clip(z, -40, 40)))
                x = z * p
                slopes.append(p + x * (1 - p))
                layers.append(x)
            logits = (x @ weights[-1] + biases[-1]).reshape(-1, 24)
            d = np.exp(logits - logits.max(axis=1, keepdims=True))
            d /= d.sum(axis=1, keepdims=True)
            d[np.arange(len(y)), y] -= 1
            d *= np.where((y >= 3) & (y < 12), 3.0, 1.0)[:, None] / len(y)
            d = d.reshape(len(idx), -1)
            step += 1
            lr = (0.003 if epoch < 0.8 * epochs else 0.0006) * np.sqrt(1 - 0.999**step) / (1 - 0.9**step)
            for j in reversed(range(4)):
                dw = layers[j].T @ d
                db = d.sum(axis=0)
                if j:
                    d = (d @ weights[j].T) * slopes[j - 1]
                for k, g in ((j, dw), (j + 4, db)):
                    m[k] *= 0.9
                    m[k] += 0.1 * g
                    v[k] *= 0.999
                    v[k] += 0.001 * g * g
                    params[k] -= lr * m[k] / (np.sqrt(v[k]) + 1e-8)
        if epoch % 5 == 4 or epoch + 1 == epochs:
            print(level, epoch + 1, flush=True)
            state = {f"w{j}": w.T.copy() for j, w in enumerate(weights)}
            state.update({f"b{j}": b for j, b in enumerate(biases)})
            tmp = root / f"{tag}{level}.partial.npz"
            np.savez(tmp, **state)
            tmp.replace(root / f"{tag}{level}.npz")
