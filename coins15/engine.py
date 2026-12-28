"""The rule and the pretend account. Plain arithmetic, no AI, and it never looks ahead:
a choice made on a Sunday evening (UTC) uses prices up to that evening, and buys at the next open."""
import numpy as np

from .plan import PLAN, day


class Prices:
    def __init__(self, t, banned=(), only=None):
        self.names, self.day, self.o, self.c, self.v = (t[k] for k in ("names", "day", "o", "c", "v"))
        self.at = {n: j for j, n in enumerate(self.names)}
        self.btc = self.at["BTC"]
        self.row0 = int(self.day[0])
        self.allowed = np.array([is_coin(n, self.at) and n not in banned and (only is None or n in only)
                                 for n in self.names])
        there = ~np.isnan(self.c)
        fresh = [not there[:max(0, self.row(PLAN["stock_tokens_from"])), j].any() for j in range(len(self.names))]
        self.stocks = np.array([a and str(n).endswith("B") for a, n in zip(fresh, self.names)])
        self.allowed &= ~self.stocks
        run = np.zeros(there.shape, int)                  # days in a row with trading, up to today
        for i in range(len(run)):
            run[i] = np.where(there[i], (run[i - 1] if i else 0) + 1, 0)
        self.run, self.kept = run, {}

    def row(self, d):
        return (day(d) if isinstance(d, str) else int(d)) - self.row0

    def biggest(self, i, n=None):
        """The n most traded coins as known at the close of row i, biggest first."""
        n = n or PLAN["coins"]
        if (i, n) not in self.kept:
            days = PLAN["size_days"]
            ok = np.flatnonzero(self.allowed & (self.run[i] >= max(days, PLAN["min_history_days"])))
            if len(ok):
                move = np.diff(np.log(self.c[i - days + 1:i + 1, ok]), axis=0).std(axis=0)
                ok = ok[move >= PLAN["pegged_below_daily_move"]]
            size = np.median(self.v[i - days + 1:i + 1, ok], axis=0) if len(ok) else np.array([])
            self.kept[i, n] = ok[np.argsort(-size, kind="stable")][:n]
        return self.kept[i, n]

    def rising(self, i):
        """Bitcoin closed above its own average."""
        n = PLAN["btc_average_days"]
        return i + 1 >= n and self.c[i, self.btc] > self.c[i - n + 1:i + 1, self.btc].mean()


def is_coin(name, listed):
    """Not a currency, a pegged coin, gold, a wrapped coin or a leveraged token."""
    if name in PLAN["not_coins"] or name in ("BULL", "BEAR"):
        return False
    return not any(name.endswith(x) and name[:-len(x)] in listed for x in ("UP", "DOWN", "BULL", "BEAR"))


def strongest(p, back_days, hold, cash_rule=True):
    def choose(i):
        if cash_rule and not p.rising(i):
            return []
        top = p.biggest(i)
        top = top[p.run[i, top] > back_days]
        gain = p.c[i, top] / p.c[i - back_days, top]
        return list(top[np.argsort(-gain, kind="stable")][:hold])
    return choose


def everything(p, cash_rule):
    return lambda i: [] if cash_rule and not p.rising(i) else list(p.biggest(i))


def just_btc(p, cash_rule):
    return lambda i: [] if cash_rule and not p.rising(i) else [p.btc]


def cost_rates(p, factor=1.0):
    r = np.full(len(p.names), PLAN["fee"] + PLAN["slippage_other"])
    for n in ("BTC", "ETH"):
        if n in p.at:
            r[p.at[n]] = PLAN["fee"] + PLAN["slippage_btc_eth"]
    return r * factor


def fill_rows(p, first_buy, last, delay=0):
    """The Mondays (as rows), one a week. A delay moves the buying, not the choosing."""
    return [r + delay for r in range(p.row(first_buy), p.row(last) + 1, 7) if r + delay <= p.row(last)]


def group(p, choose, hold, fills, last_row, delay=0, factor=1.0, money=1.0):
    """One quarter of the money. Buys at the opens in `fills`, holds until the next one.
    Returns its value at each day's close, from the first fill to last_row, and notes."""
    rate, held, cash = cost_rates(p, factor), {}, money          # held: {coin: units}
    value, earned, seen = [], np.zeros(len(p.names)), dict(costs=0.0, traded=0.0, stopped=[], picks=[])
    todo = set(fills)
    last_price = {}
    for i in range(fills[0], last_row + 1):
        for j in [j for j in held if np.isnan(p.c[i, j])]:        # it stopped trading: sold at a loss
            got = held.pop(j) * last_price[j] * (1 - PLAN["stopped_trading_loss"]) * (1 - rate[j])
            earned[j] += got
            cash += got
            seen["stopped"].append((str(p.names[j]), int(p.day[i])))
        if i in todo:
            pick = [j for j in choose(i - 1 - delay) if not np.isnan(p.o[i, j])]
            now = {j: u * p.o[i, j] for j, u in held.items()}
            total = cash + sum(now.values())
            both = set(now) | set(pick)
            for _ in range(3):                                    # leave room for the costs
                cost = 0.0 if _ == 0 else paid
                each = (total - cost) / hold
                paid = sum(abs((each if j in pick else 0.0) - now.get(j, 0.0)) * rate[j] for j in both)
            for j in both:
                new, old = (each if j in pick else 0.0), now.get(j, 0.0)
                earned[j] += old - new - abs(new - old) * rate[j]
                seen["traded"] += abs(new - old) / total
            seen["costs"] += paid
            cash = total - paid - each * len(pick)
            held = {j: each / p.o[i, j] for j in pick}
            seen["picks"].append((int(p.day[i]), [str(p.names[j]) for j in pick]))
        last_price = {j: p.c[i, j] for j in held}
        value.append(cash + sum(u * p.c[i, j] for j, u in held.items()))
    for j, u in held.items():
        earned[j] += u * p.c[last_row, j]
    return np.array(value), earned, seen


def account(p, choose, hold, first_buy, last, delay=0, factor=1.0, money=None):
    """Four groups. All start in the first week; after that one group is chosen again each week,
    so each choice is held for four weeks (the first ones for one to four)."""
    n, money = PLAN["groups"], money or PLAN["start_money"]
    weeks, end = fill_rows(p, first_buy, last, delay), p.row(last)
    parts = [group(p, choose, hold, [w for k, w in enumerate(weeks) if k == 0 or k % n == g],
                   end, delay, factor, money / n) for g in range(n)]
    return dict(value=sum(x[0] for x in parts), groups=[x[0] for x in parts], start=weeks[0], money=money,
                earned=sum(x[1] for x in parts), seen=[x[2] for x in parts])


def hold_btc(p, first_buy, last, delay=0, factor=1.0):
    a, b, money = p.row(first_buy) + delay, p.row(last), PLAN["start_money"]
    units = money * (1 - cost_rates(p, factor)[p.btc]) / p.o[a, p.btc]
    return units * p.c[a:b + 1, p.btc]


def random_picks(p, hold, first_buy, last, rng, sets):
    """Final money, before costs, of accounts that pick at random from the same coins on the same
    dates and are in cash on the same dates."""
    weeks, end, n = fill_rows(p, first_buy, last), p.row(last), PLAN["groups"]
    out = np.zeros(sets)
    for g in range(n):
        mine = [w for k, w in enumerate(weeks) if k == 0 or k % n == g]
        total = np.ones(sets)
        for w, nxt in zip(mine, mine[1:] + [None]):
            if not p.rising(w - 1):
                continue
            grow = np.array([growth(p, j, w, nxt, end) for j in p.biggest(w - 1)])
            pick = rng.random((sets, len(grow))).argsort(axis=1)[:, :hold]
            total *= (grow[pick].sum(axis=1) + max(0, hold - len(grow))) / hold
        out += total * PLAN["start_money"] / n
    return out


def growth(p, j, w, nxt, end):
    """What $1 in a coin becomes from the open of row w to the open of row nxt (or the last close)."""
    if np.isnan(p.o[w, j]):
        return 1.0
    stop = end if nxt is None else nxt
    gone = np.flatnonzero(np.isnan(p.c[w:stop + 1, j]))
    if len(gone):
        return p.c[w + gone[0] - 1, j] * (1 - PLAN["stopped_trading_loss"]) / p.o[w, j]
    return (p.c[end, j] if nxt is None else p.o[nxt, j]) / p.o[w, j]
