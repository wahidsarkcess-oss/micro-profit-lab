"""Figures about a line of daily account values."""
import numpy as np

from .plan import PLAN


def year_of(days):
    return np.asarray(days).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970


def worst_drop(value, start):
    v = np.concatenate([[start], value])
    return float((1 - v / np.maximum.accumulate(v)).max())


def log_steps(value, start):
    return np.diff(np.log(np.concatenate([[start], value])))


def weekly(steps):
    n = len(steps) // 7 * 7
    return steps[:n].reshape(-1, 7).sum(axis=1)


def summary(value, start, days):
    s, w = log_steps(value, start), weekly(log_steps(value, start))
    y = year_of(days)
    back = np.expm1(w)
    return dict(final=round(float(value[-1]), 2), result_pct=round(100 * (value[-1] / start - 1), 1),
                per_year_pct=round(100 * float(np.expm1(s.sum() * 365.25 / len(s))), 1),
                worst_drop_pct=round(100 * worst_drop(value, start), 1),
                sharpe=round(float(back.mean() / back.std() * 52 ** 0.5), 3) if back.std() else 0.0,
                by_year_pct={int(k): round(100 * float(np.expm1(s[y == k].sum())), 1) for k in np.unique(y)})


def yearly_lead(a, b, days):
    """Our growth minus Bitcoin's, as logs, for each calendar year."""
    y = year_of(days)
    return {int(k): float((a - b)[y == k].sum()) for k in np.unique(y)}


def reshuffled_ahead(lead_weekly, rng):
    """Share of reshuffled histories (8-week blocks) that still end ahead of Bitcoin."""
    n, size = len(lead_weekly), PLAN["reshuffle_block_weeks"]
    k = -(-n // size)
    first = rng.integers(0, n, (PLAN["reshuffles"], k))
    idx = (first[:, :, None] + np.arange(size)) % n
    return float((lead_weekly[idx].reshape(len(first), -1)[:, :n].sum(axis=1) > 0).mean())


def lead_needed(lead_weekly):
    """The yearly lead over Bitcoin (in percent) that this much history could show at 90%."""
    n, size = len(lead_weekly), PLAN["reshuffle_block_weeks"]
    x = lead_weekly - lead_weekly.mean()
    long_run = x.var() + 2 * sum((1 - k / size) * float(x[k:] @ x[:-k]) / n for k in range(1, size))
    return round(100 * float(np.expm1(1.2816 * (max(long_run, 1e-12) / n) ** 0.5 * 52)), 1)
