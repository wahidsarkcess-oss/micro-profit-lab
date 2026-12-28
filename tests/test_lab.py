import io
import json
import zipfile

import numpy as np
import pytest

from lab import bars, check, engine, run, sources, stats, strategies
from lab.plan import PLAN, fingerprint, months
from tests.fake import START, flat, walk


def quiet(market, price, n=700, atr=None, **kw):
    """A calm market in which only what the test changes can happen."""
    p = flat(n, price, 0.00003 * price, **kw)
    f = strategies.frame(p)
    f["atr15"][:] = atr
    return p, engine.Market(market, p, f)


# --- sizes and costs, against the audit's own worked figures ---

def test_eurusd_size_and_stop_match_the_audit():
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)
    n = mk.size(100)
    assert n == 1000                                                   # 0.01 lot
    assert mk.cost[100] == pytest.approx(0.00008)                      # 0.8 pip
    assert 1 / n - mk.cost[100] == pytest.approx(0.00092)              # stop 9.2 pips from the bid
    assert 1 / n + mk.cost[100] == pytest.approx(0.00108)              # target 10.8 pips


def test_gold_size_fits_and_a_whole_ounce_would_not():
    p, mk = quiet("XAUUSD", 3640, atr=8.2)
    assert mk.cost[100] == pytest.approx(0.85, abs=0.01)               # $0.75 spread + $0.10 slippage
    n = mk.size(100)
    assert 0.10 <= n <= 0.12 and round(n * 100) == pytest.approx(n * 100)
    assert 1 / 1.0 - mk.cost[100] < 1                                  # one ounce: stop under $1 away


def test_ethereum_size_precision_and_refusal():
    p, mk = quiet("ETHUSD", 1580, atr=7.0)
    assert mk.cost[100] == pytest.approx(1.30, abs=0.01)
    assert mk.size(100) == pytest.approx(0.12)
    p, mk = quiet("ETHUSD", 3000, atr=15.0)
    assert mk.size(100) == 0                                           # 0.1 ETH would risk over $1


def test_trade_refused_when_smallest_size_breaks_the_risk():
    p, mk = quiet("EURUSD", 1.07, atr=0.0010)
    assert mk.size(100) == 0


def test_trade_refused_when_costs_take_over_a_quarter():
    p, mk = quiet("EURUSD", 1.07, atr=0.00001)
    n = mk.size(100)
    assert n == 0 or mk.cost[100] <= 0.25 * (1 / n + mk.cost[100])
    assert mk.size(100) == 0


def test_unknown_volatility_means_no_trade():
    p, mk = quiet("EURUSD", 1.07, atr=np.nan)
    assert mk.size(100) == 0


# --- fills ---

@pytest.mark.parametrize("market,price,atr", [("EURUSD", 1.07, 0.0008), ("XAUUSD", 3640, 8.2), ("ETHUSD", 1580, 7.0)])
@pytest.mark.parametrize("side", [1, -1])
def test_stop_loses_one_dollar_target_wins_one_dollar(market, price, atr, side):
    for move, want in ((-side * 0.02, -1.0), (side * 0.02, 1.0)):
        p = flat(700, price, 0.00003 * price)
        k = 150
        # Price slides there over many minutes, so there is no gap past the level.
        path = price * (1 + move * np.clip((np.arange(700) - k) / 300, 0, 1))
        p.update(o=path.copy(), c=path.copy(), h=path.copy(), l=path.copy())
        f = strategies.frame(p)
        f["atr15"][:] = atr
        mk = engine.Market(market, p, f)
        got, last, how = mk.trade(140, side, mk.size(139))
        assert how == ("target" if want > 0 else "stop")
        assert got == pytest.approx(want, abs=0.12 if want < 0 else 1e-9)
        assert got <= want + 1e-9                                      # never better than planned


@pytest.mark.parametrize("side", [1, -1])
def test_both_levels_in_one_minute_counts_as_a_loss(side):
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)
    for q in (mk.bid, mk.ask):
        q["h"][150] += 0.01
        q["l"][150] -= 0.01
    pnl, k, how = mk.trade(145, side, 1000)
    assert (k, how) == (150, "stop") and pnl == pytest.approx(-1.0)


@pytest.mark.parametrize("side", [1, -1])
def test_a_gap_past_the_stop_costs_more_than_a_dollar(side):
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)
    for q in (mk.bid, mk.ask):
        for f in "ohlc":
            q[f][150:] -= side * 0.0050
    pnl, k, how = mk.trade(145, side, 1000)
    assert how == "stop" and pnl == pytest.approx(-5.08, abs=0.02)


def test_time_limit_costs_exactly_the_costs_when_nothing_moves():
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)
    for side in (1, -1):
        pnl, k, how = mk.trade(100, side, 1000)
        assert how == "time" and pnl == pytest.approx(-0.08) and p["t"][k] - p["t"][100] == 240


def test_forex_is_closed_before_the_evening_and_not_opened_late():
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)                          # starts 10:00
    late = 9 * 60 + 30                                                 # 19:30
    assert mk.allowed(late)
    _, k, how = mk.trade(late, 1, 1000)
    assert p["t"][k] % 1440 == 1255 and how == "time"
    assert not mk.allowed(10 * 60)                                     # 20:00


def test_no_trade_at_the_weekend_or_after_a_gap():
    p, mk = quiet("EURUSD", 1.07, atr=0.0008, t0=START + 3 * 1440 + 600)       # Saturday
    assert not mk.allowed(100)
    p, mk = quiet("ETHUSD", 1580, atr=7.0, t0=START + 3 * 1440 + 600)
    assert mk.allowed(100)
    mk.p["t"][100:] += 30
    assert not mk.allowed(100)


def test_wide_spread_blocks_a_new_trade_and_costs_more():
    p = flat(700, 1.07, 0.00003)
    p["s"][100] *= 4
    f = strategies.frame(p)
    f["atr15"][:] = 0.0004
    mk = engine.Market("EURUSD", p, f)
    assert mk.spread[100] == pytest.approx(0.00024) and mk.spread[99] == pytest.approx(0.00006)
    assert not mk.allowed(101) and mk.allowed(100) and mk.allowed(103)


def test_spread_never_falls_below_the_brokers_usual_one():
    p = walk(40)
    p["s"] *= np.random.default_rng(0).uniform(0.1, 3, len(p["s"]))
    mk = engine.Market("EURUSD", p, strategies.frame(p))
    assert mk.spread.min() >= 0.00006 - 1e-12


def test_daily_loss_stop():
    p, mk = quiet("EURUSD", 1.07, atr=0.0008)
    mk.trade = lambda i, side, n: (-1.0, i, "stop")
    out, no = engine.run(mk, np.arange(30, 60), np.ones(30, int))
    assert len(out) == 10 and no["loss_stop"] == 20


def test_weekly_loss_stop():
    p = walk(5)
    p["s"][:] = 0.00003
    f = strategies.frame(p)
    f["atr15"][:] = 0.0008
    mk = engine.Market("EURUSD", p, f)
    mk.trade = lambda i, side, n: (-1.0, i, "stop")
    m = np.flatnonzero((mk.minute >= 600) & (mk.minute < 700))
    out, _ = engine.run(mk, m, np.ones(len(m), int))
    weeks = mk.week[[o[0] for o in out]]
    assert max(np.bincount(weeks - weeks.min())) <= 30 and len(out) == 30      # Wed, Thu, Fri: 10 a day


def test_one_position_at_a_time():
    p = walk(30, step=0.00005)
    mk = engine.Market("EURUSD", p, strategies.frame(p))
    out, _ = engine.run(mk, np.arange(len(p["t"]) - 1), np.ones(len(p["t"]) - 1, int))
    assert len(out) > 20 and all(b[0] > a[4] for a, b in zip(out, out[1:]))


# --- nothing looks ahead ---

@pytest.mark.parametrize("strategy", list(PLAN["strategies"]))
def test_no_signal_depends_on_later_prices(strategy):
    p = walk(40, step=0.00012, seed=3)
    cut = 30000
    part = {k: v[:cut] for k, v in p.items()}
    found = 0
    for x in PLAN["strategies"][strategy]:
        a, sa = strategies.RULES[strategy](p, strategies.frame(p), **x)
        b, sb = strategies.RULES[strategy](part, strategies.frame(part), **x)
        keep = a < cut - 1
        keep_b = b < cut - 1
        assert a[keep].tolist() == b[keep_b].tolist() and sa[keep].tolist() == sb[keep_b].tolist()
        found += keep.sum()
    assert found > 20


def test_changing_the_future_changes_no_size_or_spread():
    p = walk(70, step=0.00005, seed=4)
    q = {k: v.copy() for k, v in p.items()}
    cut = 45000
    for k in "ohlc":
        q[k][cut:] *= 1.5
    q["s"][cut:] *= 9
    a, b = (engine.Market("EURUSD", x, strategies.frame(x)) for x in (p, q))
    # The very first month has no month before it, so it is measured against itself. Not the rest.
    late = int(np.searchsorted(p["t"], START + 31 * 1440))
    assert late < 40000
    sizes = [a.size(i) for i in range(late, cut - 1)]
    assert sizes == [b.size(i) for i in range(late, cut - 1)] and max(sizes) > 0


def test_bigger_candles_are_used_only_once_finished():
    p = flat(60, 1.0, 0.0)
    b = bars.resample(p["t"], p["o"], p["h"], p["l"], p["c"], 15)
    k = bars.last_done(b["end"], p["t"])
    assert k[13] == -1 and k[14] == 0 and k[28] == 0 and k[29] == 1


# --- indicators against slow, plain versions ---

def test_indicators():
    x = np.random.default_rng(0).normal(0, 1, 300).cumsum() + 50
    v = np.mean(x[:20])
    for y in x[20:]:
        v = v + (y - v) * 2 / 21
    assert bars.ema(x, 20)[-1] == pytest.approx(v)
    m, s = bars.rolling_mean_std(x, 20)
    assert m[-1] == pytest.approx(x[-20:].mean()) and s[-1] == pytest.approx(x[-20:].std())
    up = np.arange(100.0)
    assert bars.rsi(up)[-1] == 100 and bars.rsi(-up)[-1] == 0
    trend = dict(o=up, h=up + 1, l=up - 1, c=up)
    chop = up % 2
    assert bars.adx(trend)[-1] > 90 and bars.adx(dict(o=chop, h=chop + 1, l=chop - 1, c=chop))[-1] < 20
    assert bars.atr(trend)[-1] == pytest.approx(2)


# --- the whole machine finds an edge that is there, and none where there is none ---

def average(market, strategy, p):
    mk = engine.Market(market, p, strategies.frame(p))
    res = [t[3] for x in PLAN["strategies"][strategy] for t in run.play(mk, strategy, x)[0]]
    return np.mean(res), len(res)


def test_pure_chance_loses_the_costs():
    got = [average("EURUSD", s, walk(250, step=0.00006, seed=k)) for s in PLAN["strategies"] for k in range(3)]
    n = sum(b for _, b in got)
    mean = sum(a * b for a, b in got) / n
    assert n > 1500 and -0.20 < mean < 0.0


def test_a_planted_edge_is_found():
    pulled = walk(250, step=0.00006, seed=5, pull=0.004)
    a, n = average("EURUSD", "mean_reversion", pulled)
    assert n > 100 and a > 0.10


def test_random_entries_match_the_chance_level():
    p = walk(120, step=0.00006, seed=8)
    mk = engine.Market("EURUSD", p, strategies.frame(p))
    trades = [t for x in PLAN["strategies"]["breakout"][:1] for t in run.play(mk, "breakout", x)[0]]
    r = stats.random_entries(mk, trades, np.random.default_rng(0), 100)
    assert len(r) == 100 and -0.25 < r.mean() < 0.02


# --- figures ---

def test_summary():
    s = stats.summary([1, -1, 1, 1, -1, -1, -1], np.arange(7) + 18262)
    assert s["trades"] == 7 and s["net"] == -1 and s["win_rate"] == pytest.approx(3 / 7)
    assert s["break_even"] == 0.5 and s["profit_factor"] == pytest.approx(0.75) and s["max_drawdown"] == 3
    assert s["account_stop_hit"] is None
    assert stats.summary([-1.0] * 120, np.arange(120))["account_stop_hit"] == "1970-04-10"
    assert stats.summary([])["trades"] == 0


def test_luck_check():
    rng, week = np.random.default_rng(1), np.repeat(np.arange(150), 6)
    good = np.where(rng.random(900) < 0.60, 1.0, -1.0)
    assert stats.chance_of_luck(good, week, rng) < 0.001
    ps = [stats.chance_of_luck(np.where(rng.random(900) < 0.5, 1.0, -1.0), week, rng) for _ in range(40)]
    assert sum(p < 0.05 for p in ps) <= 6
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


# --- reading the sources ---

def zipped(name, text):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("readme.txt", "x")
        z.writestr(name, text)
    return f.getvalue()


def test_histdata_ticks():
    csv = ("20240102 170000123,1.10420,1.10430,0\n20240102 170030000,1.10440,1.10450,0\n"
           "20240102 170059999,1.10400,1.10420,0\n20240102 170100000,1.10410,1.10420,0\n")
    b = sources.ticks_to_bars(sources.unzip_csv(zipped("DAT_ASCII_EURUSD_T_202401.csv", csv)))
    assert [str(np.datetime64(int(x), "m")) for x in b["t"]] == ["2024-01-02T22:00", "2024-01-02T22:01"]
    assert [b[k][0] for k in "ohlc"] == pytest.approx([1.10425, 1.10445, 1.1041, 1.1041])
    assert b["s"][0] == pytest.approx(0.00040 / 3)
    late = sources.ticks_to_bars(b"20231231 235959000,1.1,1.2,0\n")
    assert str(np.datetime64(int(late["t"][0]), "m")) == "2024-01-01T04:59"


@pytest.mark.parametrize("day,hour,want", [
    ("20240112", "17", "2024-01-12T22:00"),        # winter in both London and New York
    ("20240712", "17", "2024-07-12T21:00"),        # summer in both
    ("20240315", "16", "2024-03-15T21:00"),        # New York has changed its clocks, London hasn't
    ("20240630", "23", "2024-07-01T03:00")])       # past midnight in London
def test_histdata_clock_follows_london(day, hour, want):
    b = sources.ticks_to_bars(f"{day} {hour}0000000,1.1,1.2,0\n".encode())
    assert str(np.datetime64(int(b["t"][0]), "m")) == want


def test_price_check_notices_a_wrong_clock(monkeypatch):
    p = walk(400, step=0.00005, seed=2)
    days = np.unique(p["t"] // 1440)
    at = {}
    for d in days:
        k = np.searchsorted(p["t"], d * 1440 + 850 - sources.summer_minutes(d, "Europe/Berlin"))
        at[str(np.datetime64(int(d), "D"))] = p["o"][k]
    text = "TIME_PERIOD,OBS_VALUE\n" + "".join(f"{d},{v}\n" for d, v in at.items())
    monkeypatch.setattr(sources, "get", lambda *a, **k: text.encode())
    r = check.report("EURUSD", p, [(2020, 1), (2021, 1)], None)["second_source"]
    n = "European Central Bank, "
    assert r[n + "at its own time"]["middle_gap_pct"] == r[n + "summer"]["middle_gap_pct"] == 0
    assert r[n + "an hour later"]["middle_gap_pct"] > 0.02 and r[n + "summer"]["days"] > 100


def test_binance_minutes_in_both_clock_units():
    row = "{},100,101,99,100.5,3,x,1,1,1,1,0\n"
    text = "open_time,open\n" + row.format(1704067200000) + row.format(1735689600000000)
    b = sources.klines_to_bars(sources.unzip_csv(zipped("ETHUSDT-1m.csv", text)))
    assert [str(np.datetime64(int(x), "m")) for x in b["t"]] == ["2024-01-01T00:00", "2025-01-01T00:00"]


def test_histdata_download_asks_for_the_right_file(monkeypatch):
    asked = []

    def get(url, data=None, headers=None, tries=5):
        asked.append((url, data))
        if data is None:
            return b'<form><input type="hidden" name="tk" id="tk" value="abc123" /></form>'
        return zipped("a.csv", "20240102 170000123,1.10420,1.10430,0\n")
    monkeypatch.setattr(sources, "get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert len(sources.histdata("EURUSD", 2024, 1)["t"]) == 1
    assert "eurusd/2024/1" in asked[0][0] and b"tk=abc123" in asked[1][1] and b"datemonth=202401" in asked[1][1]
    monkeypatch.setattr(sources, "get", lambda *a, **k: b"<html>nothing</html>")
    with pytest.raises(RuntimeError):
        sources.histdata("EURUSD", 2024, 1)


# --- the unseen prices open once, and only for the plan that was written down ---

@pytest.fixture
def small(tmp_path, monkeypatch):
    monkeypatch.setitem(PLAN, "older", ["2020-01", "2020-04"])
    monkeypatch.setitem(PLAN, "unseen", ["2020-05", "2020-08"])
    monkeypatch.setitem(PLAN, "random_sets", 20)
    monkeypatch.setitem(PLAN, "bootstrap", 500)
    monkeypatch.setattr(run, "CACHE", tmp_path)
    monkeypatch.setattr(run, "OUT", tmp_path)
    allp = {"EURUSD": walk(260, step=0.00006), "XAUUSD": walk(260, 1900, 0.10, 2, spread=0.2),
            "ETHUSD": walk(260, 400, 0.15, 3, spread=0.0, weekend=False)}
    opened = []

    def month(market, y, m, cache):
        opened.append((y, m))
        p = allp[market]
        a, b = (int(np.datetime64(f"{y}-{x:02d}-01", "m").astype(np.int64)) for x in (m, m + 1))
        k = (p["t"] >= a) & (p["t"] < b)
        return {n: v[k] for n, v in p.items()}
    monkeypatch.setattr(sources, "month", month)
    return tmp_path, opened


def test_whole_run_from_older_to_unseen(small, monkeypatch):
    out, opened = small
    run.older()
    assert max(opened) == (2020, 4)                                    # the older step never reads the rest
    a = json.loads((out / "older.json").read_text())
    assert a["tries"] == 36 and len(a["pairs"]) == 9
    run.unseen()
    b = json.loads((out / "unseen.json").read_text())
    assert len(b["pairs"]) == 9 and not any(f["passed"] for f in b["pairs"].values())
    first = int(np.datetime64("2020-05-01", "D").astype(int))
    assert all(min(map(int, f["by_year"] or {2020: 0})) == 2020 for f in b["pairs"].values()) and first
    assert "0 of 9 passed" in (out / "RESULTS.md").read_text()
    with pytest.raises(SystemExit):
        run.unseen()
    (out / "unseen.json").unlink()
    a["fingerprint"] = "changed"
    (out / "older.json").write_text(json.dumps(a))
    with pytest.raises(SystemExit):
        run.unseen()


def test_warm_up_months_carry_no_trades(small):
    mk = run.stretch("EURUSD", "unseen")
    t, _ = run.play(mk, "breakout", PLAN["strategies"]["breakout"][0])
    assert t and mk.p["t"][0] < mk.first <= mk.p["t"][min(x[0] for x in t)]


def test_every_pass_mark_can_fail_a_strategy():
    good = dict(trades=700, net=50.0, luck_adjusted=0.01, profit_factor=1.4, random_share_as_good=0.0, max_drawdown=20.0,
                net_with_higher_costs=10.0, older_net=5.0, by_year={2024: {"net": 1}, 2025: {"net": 1}, 2026: {"net": -1}})
    assert all(run.marks(good).values()) and len(run.marks(good)) == 9
    for k, bad in dict(trades=599, net=-1.0, luck_adjusted=0.06, profit_factor=1.3, random_share_as_good=0.06,
                       max_drawdown=100.0, net_with_higher_costs=0.0, older_net=-1.0,
                       by_year={2024: {"net": 1}, 2025: {"net": -1}, 2026: {"net": -1}}).items():
        assert sum(not v for v in run.marks({**good, k: bad}).values()) == 1, k


def test_plan_and_fingerprint():
    assert len(months(["2020-01", "2023-12"])) == 48 and len(months(["2024-01", "2026-11"])) == 35
    assert months(["2023-12", "2024-01"]) == [(2023, 12), (2024, 1)]
    assert len(fingerprint()) == 64 and fingerprint() == fingerprint()
