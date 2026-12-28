"""Bigger candles and indicators. Every value at bar k uses bar k and earlier bars only."""
import numpy as np


def resample(t, o, h, l, c, size):
    """Candles of `size` minutes. `end` is the first minute after the candle."""
    b = t // size
    _, start, n = np.unique(b, return_index=True, return_counts=True)
    return dict(end=(b[start] + 1) * size, o=o[start], h=np.maximum.reduceat(h, start),
                l=np.minimum.reduceat(l, start), c=c[start + n - 1])


def last_done(end, t):
    """For each 1-minute bar t: the newest bigger candle that had finished when t closed (-1: none)."""
    return np.searchsorted(end, t + 1, side="right") - 1


def smooth(x, alpha, start):
    """Running average: seeded with the plain average of the first `start` values."""
    out = np.full(len(x), np.nan)
    if len(x) < start:
        return out
    v = float(np.mean(x[:start]))
    out[start - 1] = v
    for i, xi in enumerate(x[start:].tolist(), start):
        v += alpha * (xi - v)
        out[i] = v
    return out


def ema(x, n):
    return smooth(x, 2 / (n + 1), n)


def wilder(x, n):
    return smooth(x, 1 / n, n)


def true_range(b):
    pc = np.r_[b["c"][0], b["c"][:-1]]
    return np.maximum(b["h"], pc) - np.minimum(b["l"], pc)


def atr(b, n=14):
    return wilder(true_range(b), n)


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up, dn = wilder(np.maximum(d, 0), n), wilder(np.maximum(-d, 0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(up + dn > 0, 100 * up / (up + dn), np.where(np.isnan(up), np.nan, 50.0))


def adx(b, n=14):
    up, dn = np.diff(b["h"], prepend=b["h"][0]), -np.diff(b["l"], prepend=b["l"][0])
    pdm, mdm = np.where((up > dn) & (up > 0), up, 0.0), np.where((dn > up) & (dn > 0), dn, 0.0)
    p, m = wilder(pdm, n), wilder(mdm, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        dx = np.where(p + m > 0, 100 * np.abs(p - m) / (p + m), 0.0)
    out = np.full(len(dx), np.nan)
    if len(dx) >= 2 * n:
        out[n - 1:] = wilder(dx[n - 1:], n)
    return out


def rolling_mean_std(x, n):
    m, s = np.full(len(x), np.nan), np.full(len(x), np.nan)
    if len(x) >= n:
        w = np.lib.stride_tricks.sliding_window_view(x, n)
        m[n - 1:], s[n - 1:] = w.mean(1), w.std(1)
    return m, s


def before_high_low(b, n):
    """Highest high and lowest low of the n bars BEFORE each bar."""
    hi, lo = np.full(len(b["h"]), np.nan), np.full(len(b["h"]), np.nan)
    if len(hi) > n:
        hi[n:] = np.lib.stride_tricks.sliding_window_view(b["h"], n)[:-1].max(1)
        lo[n:] = np.lib.stride_tricks.sliding_window_view(b["l"], n)[:-1].min(1)
    return hi, lo


def prev(x, k=1):
    out = np.full(len(x), np.nan)
    out[k:] = x[:-k]
    return out
