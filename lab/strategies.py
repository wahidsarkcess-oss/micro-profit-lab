"""The three strategies. Each answers: at the close of which 1-minute bars does it want to
buy (+1) or sell (-1)? The engine enters at the next bar, never at the signal's own price."""
import numpy as np

from . import bars


def frame(p):
    """Everything the strategies look at, worked out once per market."""
    b5, b15 = (bars.resample(p["t"], p["o"], p["h"], p["l"], p["c"], n) for n in (5, 15))
    k5, k15 = bars.last_done(b5["end"], p["t"]), bars.last_done(b15["end"], p["t"])
    f = dict(b5=b5, b15=b15, k5=k5, k15=k15, atr15=bars.atr(b15), adx15=bars.adx(b15), atr5=bars.atr(b5),
             rsi5=bars.rsi(b5["c"]), fast15=bars.ema(b15["c"], 20), slow15=bars.ema(b15["c"], 50))
    # The minute at which each 5-minute candle finishes, and the 15-minute candle known by then.
    f["done5"] = np.searchsorted(k5, np.arange(len(b5["c"])), side="left")
    known = np.minimum(f["done5"], len(p["t"]) - 1)
    # A candle that is only known after a gap in the prices is old news: no signal from it.
    f["ready"] = (f["done5"] < len(p["t"])) & (p["t"][known] + 1 - b5["end"] <= 5)
    f["k15at5"] = np.where(f["ready"], k15[known], -1)
    return f


def at(x, k):
    """x[k], or nothing where no candle had finished yet."""
    return np.where(k >= 0, x[np.maximum(k, 0)], np.nan)


def trend_pullback(p, f, adx_min, ema):
    """15-minute trend, a dip back to the 5-minute average, then a 1-minute close past the last
    5-minute candle. Not when the move already looks exhausted (RSI over 70 or under 30)."""
    b5, k5, k15 = f["b5"], f["k5"], f["k15"]
    avg = bars.ema(b5["c"], ema)
    dip = np.lib.stride_tricks.sliding_window_view
    touch_l, touch_h = (np.zeros(len(avg), bool) for _ in range(2))
    if len(avg) >= 3:
        touch_l[2:] = dip(b5["l"] <= avg, 3).any(1)
        touch_h[2:] = dip(b5["h"] >= avg, 3).any(1)
    fast, slow, strong = at(f["fast15"], k15), at(f["slow15"], k15), at(f["adx15"], k15) >= adx_min
    r = at(f["rsi5"], k5)
    c, before = p["c"], bars.prev(p["c"])
    hi, lo = at(b5["h"], k5), at(b5["l"], k5)
    a = at(avg, k5)
    up = strong & (fast > slow) & (at(touch_l, k5) == 1) & (c > hi) & (before <= hi) & (c > a) & (r < 70)
    dn = strong & (fast < slow) & (at(touch_h, k5) == 1) & (c < lo) & (before >= lo) & (c < a) & (r > 30)
    return pack(np.arange(len(c)), up, dn)


def breakout(p, f, lookback, vol):
    """A 5-minute close beyond the high or low of the last hours, with rising volatility and a
    candle that closes near its end (a weak close is treated as a false break)."""
    b5, k = f["b5"], f["k15at5"]
    hi15, lo15 = bars.before_high_low(f["b15"], lookback)
    # Levels come from finished 15-minute candles before the newest finished one.
    hi, lo, a15 = at(hi15, k), at(lo15, k), at(f["atr15"], k)
    c, before = b5["c"], bars.prev(b5["c"])
    rng = b5["h"] - b5["l"]
    with np.errstate(divide="ignore", invalid="ignore"):
        place = np.where(rng > 0, (c - b5["l"]) / rng, 0.5)
    lively = f["atr5"] >= vol * bars.rolling_mean_std(np.nan_to_num(f["atr5"]), 50)[0]
    up = lively & (c > hi + 0.1 * a15) & (before <= hi) & (place >= 0.75)
    dn = lively & (c < lo - 0.1 * a15) & (before >= lo) & (place <= 0.25)
    return pack(f["done5"], up & f["ready"], dn & f["ready"])


def mean_reversion(p, f, adx_max, width):
    """Only in a sideways market: price closed outside its usual 5-minute band with an extreme
    RSI, and the next candle closes back inside."""
    b5 = f["b5"]
    m, s = bars.rolling_mean_std(b5["c"], 20)
    lo, hi, c, r = m - width * s, m + width * s, b5["c"], f["rsi5"]
    calm = at(f["adx15"], f["k15at5"]) < adx_max
    up = calm & (bars.prev(c) < bars.prev(lo)) & (bars.prev(r) < 30) & (c >= lo)
    dn = calm & (bars.prev(c) > bars.prev(hi)) & (bars.prev(r) > 70) & (c <= hi)
    return pack(f["done5"], up & f["ready"], dn & f["ready"])


def pack(minute, up, dn):
    i = np.flatnonzero(up | dn)
    return minute[i].astype(np.int64), np.where(up[i], 1, -1)


RULES = {"trend_pullback": trend_pullback, "breakout": breakout, "mean_reversion": mean_reversion}
