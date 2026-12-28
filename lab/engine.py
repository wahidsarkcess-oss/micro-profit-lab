"""Pretend trading with real costs. One position at a time. If the stop and the target are both
inside the same minute, the trade counts as a loss."""
import math

import numpy as np

from .plan import PLAN


class Market:
    def __init__(self, name, p, f, cost_factor=1.0, first=0):
        """first: minute from which trades may start (earlier bars only warm up the indicators)."""
        m = PLAN["markets"][name]
        self.name, self.m, self.p, self.f, self.first = name, m, p, f, first
        self.usual = m["spread_abs"] * np.ones(len(p["t"])) if "spread_abs" in m else m["spread_rel"] * p["o"]
        wide = widening(p)
        self.wide = wide
        self.spread = self.usual * wide * cost_factor
        slip = m["slip_abs"] * np.ones(len(p["t"])) if "slip_abs" in m else m["slip_rel"] * p["o"]
        self.slip = slip * cost_factor
        half = self.spread / 2
        self.bid = {k: p[k] - half for k in "ohlc"}
        self.ask = {k: p[k] + half for k in "ohlc"}
        self.atr = np.where(f["k15"] >= 0, f["atr15"][np.maximum(f["k15"], 0)], np.nan)
        self.cost = self.spread + 2 * self.slip
        self.minute = p["t"] % 1440
        day = p["t"] // 1440
        self.day, self.week = day, (day + 3) // 7                  # weeks start on Monday
        self.weekday = (day + 3) % 7
        end = p["t"] + PLAN["max_hold_minutes"]
        if m["flat_minute"] is not None:
            end = np.minimum(end, day * 1440 + m["flat_minute"])
        self.last = np.searchsorted(p["t"], end, side="right") - 1

    def size(self, i):
        """Largest trade whose $1 stop still lies at least one usual 15-minute range away.
        Costs are inside the $1. Returns 0 where the smallest trade would break a rule."""
        step, low, risk = self.m["step"], self.m["min_size"], PLAN["risk_usd"]
        room = PLAN["min_stop_atr15"] * self.atr[i] + self.cost[i]
        if not room > 0:
            return 0.0
        n = math.floor(risk / room / step + 1e-9) * step
        if n < low - 1e-12:
            return 0.0
        n = round(n, 8)
        return n if self.cost[i] <= PLAN["max_cost_share"] * (PLAN["win_usd"] / n + self.cost[i]) else 0.0

    def allowed(self, i):
        """May a trade start at bar i? Signals are seen at the close of bar i-1."""
        if i < 1 or i >= len(self.day) or self.p["t"][i] < self.first or self.p["t"][i] - self.p["t"][i - 1] > 5:
            return False
        a, b = self.m["hours"]
        if not a * 60 <= self.minute[i] < b * 60 or (self.m["flat_minute"] is not None and self.weekday[i] > 4):
            return False
        return self.wide[i - 1] <= PLAN["max_spread_vs_usual"] and self.last[i] > i

    def trade(self, i, side, n):
        """Enter at the open of bar i. Returns (dollars won or lost, last bar, how it ended)."""
        j = self.last[i] + 1
        slip = self.slip[i]
        if side > 0:
            q, fill = self.bid, self.ask["o"][i] + slip
            stop, goal = fill - PLAN["risk_usd"] / n + slip, fill + PLAN["win_usd"] / n
            hit_s, hit_g = q["l"][i:j] <= stop, q["h"][i:j] >= goal
        else:
            q, fill = self.ask, self.bid["o"][i] - slip
            stop, goal = fill + PLAN["risk_usd"] / n - slip, fill - PLAN["win_usd"] / n
            hit_s, hit_g = q["h"][i:j] >= stop, q["l"][i:j] <= goal
        ks = int(hit_s.argmax()) if hit_s.any() else j - i
        kg = int(hit_g.argmax()) if hit_g.any() else j - i
        if ks == kg == j - i:
            k, how = j - 1, "time"
            out = q["c"][k] - side * slip
        elif ks <= kg:
            k, how = i + ks, "stop"
            out = (min(stop, q["o"][k]) if side > 0 else max(stop, q["o"][k])) - side * slip
        else:
            k, how = i + kg, "target"
            out = goal
        return side * (out - fill) * n, k, how


def widening(p):
    """How much wider than usual the spread is, minute by minute (1 = usual).
    With bid and ask in the source: against last month's daytime middle value.
    Without (Ethereum): doubled right after a minute that moved over 3 times its usual range."""
    n = len(p["t"])
    if p["s"].max() > 0:
        rel = p["s"] / p["c"]
        month = (p["t"] // 1440).astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)
        hour = p["t"] % 1440 // 60
        base, out = None, np.ones(n)
        for m in np.unique(month):
            here = month == m
            day = rel[here & (hour >= 7) & (hour < 20)]
            own = float(np.median(day)) if len(day) else base
            use = base if base else own
            out[here] = rel[here] / use if use else 1.0
            base = own or base
        return np.clip(out, 1.0, PLAN["max_widening"])
    move = p["h"] - p["l"]
    day = p["t"] // 1440
    _, start = np.unique(day, return_index=True)
    usual, last = np.empty(n), None
    for a, b in zip(start, np.r_[start[1:], n]):
        own = float(np.median(move[a:b]))
        usual[a:b] = last if last else own
        last = own or last
    fast = np.r_[False, (move > 3 * usual)[:-1]]
    return np.where(fast, 2.0, 1.0)


def run(mk, minutes, sides):
    """Trades one strategy through the whole stretch, with the daily and weekly loss stops."""
    out, busy, day, week, dl, wl = [], -1, None, None, 0.0, 0.0
    refused = dict(small=0, rules=0, loss_stop=0)
    for s, side in zip(minutes.tolist(), sides.tolist()):
        i = s + 1                                     # the bar after the signal
        if i <= busy:
            continue
        if not mk.allowed(i):
            refused["rules"] += 1
            continue
        if mk.day[i] != day:
            day, dl = mk.day[i], 0.0
        if mk.week[i] != week:
            week, wl = mk.week[i], 0.0
        if dl <= -PLAN["daily_loss_stop"] or wl <= -PLAN["weekly_loss_stop"]:
            refused["loss_stop"] += 1
            continue
        n = mk.size(i - 1)                            # sized on what was known at the signal
        if not n:
            refused["small"] += 1
            continue
        pnl, k, how = mk.trade(i, side, n)
        busy, dl, wl = k, dl + pnl, wl + pnl
        out.append((i, side, n, pnl, k, how))
    return out, refused
