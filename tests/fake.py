"""Made-up prices for the tests. No real price is in this project."""
import numpy as np

START = 26297280            # 2020-01-01 00:00 UTC, in minutes


def walk(days=60, start=1.10, step=0.0001, seed=1, drift=0.0, spread=0.00003, weekend=True, t0=START, pull=0.0):
    rng = np.random.default_rng(seed)
    t = t0 + np.arange(days * 1440)
    e = rng.normal(drift, step, (len(t), 4))
    path = np.cumsum(e.ravel())
    if pull:                                # a price that is pulled back to its average
        x, out = 0.0, np.empty(e.size)
        for i, v in enumerate(e.ravel().tolist()):
            x += v - pull * x
            out[i] = x
        path = out
    q = start + path.reshape(-1, 4)
    p = dict(t=t, o=q[:, 0], h=q.max(1), l=q.min(1), c=q[:, 3], s=np.full(len(t), spread))
    if weekend:
        keep = (t // 1440 + 3) % 7 < 5
        p = {k: v[keep] for k, v in p.items()}
    return p


def flat(n, price, spread, t0=START + 600):
    """n quiet minutes, starting Wednesday 2020-01-01 10:00."""
    one = np.full(n, float(price))
    return dict(t=t0 + np.arange(n), o=one.copy(), h=one.copy(), l=one.copy(), c=one.copy(), s=np.full(n, spread))
