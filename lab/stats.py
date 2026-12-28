"""Figures for a list of trades, and the checks against luck."""
import numpy as np

from .plan import PLAN


def summary(pnl, day=None):
    pnl = np.asarray(pnl, float)
    n = len(pnl)
    if not n:
        return dict(trades=0, net=0.0, average=0.0, win_rate=None, break_even=None, profit_factor=None,
                    max_drawdown=0.0, average_win=None, average_loss=None)
    win, loss = pnl[pnl > 0], -pnl[pnl <= 0]
    aw, al = (float(win.mean()) if len(win) else 0.0), (float(loss.mean()) if len(loss) else 0.0)
    curve = np.r_[0.0, pnl.cumsum()]
    out = dict(trades=n, net=float(pnl.sum()), average=float(pnl.mean()), win_rate=len(win) / n,
               break_even=al / (aw + al) if aw + al else None,
               profit_factor=float(win.sum() / loss.sum()) if loss.sum() > 0 else None,
               max_drawdown=float((np.maximum.accumulate(curve) - curve).max()),
               average_win=aw, average_loss=al)
    if day is not None:
        deep = np.flatnonzero(np.maximum.accumulate(curve) - curve >= PLAN["account_stop"])
        out["account_stop_hit"] = str(np.datetime64(int(day[deep[0] - 1]), "D")) if len(deep) else None
    return out


def chance_of_luck(pnl, week, rng):
    """How often would a strategy with no profit at all do this well? Whole weeks are redrawn,
    so trades that share a week stay together."""
    pnl = np.asarray(pnl, float)
    if len(pnl) < 2 or pnl.mean() <= 0:
        return 1.0
    _, w = np.unique(week, return_inverse=True)
    n = w.max() + 1
    tot, cnt = np.bincount(w, pnl - pnl.mean(), n), np.bincount(w, minlength=n)
    seen = 0
    for _ in range(PLAN["bootstrap"] // 500):
        pick = rng.integers(0, n, (500, n))
        seen += int((tot[pick].sum(1) / cnt[pick].sum(1) >= pnl.mean()).sum())
    return (seen + 1) / (PLAN["bootstrap"] + 1)


def holm(ps):
    """Corrects the chances for having tried several things (Holm's method)."""
    order, out, top = np.argsort(ps), [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        top = max(top, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = top
    return out


def random_entries(mk, trades, rng, sets):
    """Same month, same hour, same direction, same size rule, stop, target and costs, but a random
    minute. Returns the average result of each random set."""
    month = (mk.day.astype("datetime64[D]")).astype("datetime64[M]").astype(np.int64)
    key = month * 24 + mk.minute // 60
    order = np.argsort(key, kind="stable")
    ks = key[order]
    memo, res = {}, np.full((len(trades), sets), np.nan)
    for r, (i, side, *_) in enumerate(trades):
        a, b = np.searchsorted(ks, key[i]), np.searchsorted(ks, key[i], side="right")
        got, tries = 0, 0
        while got < sets and tries < 40:
            tries += 1
            for x in order[rng.integers(a, b, sets - got)].tolist():
                if (x, side) not in memo:
                    n = mk.size(x - 1) if mk.allowed(x) else 0
                    memo[x, side] = mk.trade(x, side, n)[0] if n else None
                v = memo[x, side]
                if v is not None:
                    res[r, got] = v
                    got += 1
    return np.nanmean(res, axis=0)
