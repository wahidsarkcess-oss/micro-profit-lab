"""Made-up prices only."""
import io
import json
import zipfile

import numpy as np
import pytest

from coins15 import engine, run, sources, stats
from coins15.plan import PLAN, day


def made_up(seed=1, coins=24, days=1300, keep=0.0, start="2020-06-01", drift=0.001):
    """Random coins. With keep above 0, a coin that did well tends to go on doing well."""
    rng = np.random.default_rng(seed)
    names = ["BTC", "ETH"] + [f"C{k:02d}" for k in range(coins - 2)]
    mood, steps = np.zeros(coins), []
    for _ in range(days):
        mood = 0.98 * mood + rng.normal(0, 1, coins)
        steps.append(rng.normal(drift, 0.04, coins) + keep * mood)
    c = 100 * np.exp(np.cumsum(steps, axis=0))
    o = np.vstack([np.full(coins, 100.0), c[:-1]])
    v = np.tile(np.linspace(9e8, 1e8, coins), (days, 1))
    return dict(names=np.array(names), day=np.arange(day(start), day(start) + days), o=o, c=c, v=v)


FIRST, LAST = "2021-01-04", "2023-06-25"
ALL = dict(back_days=28, hold=3)


def test_dates_are_mondays_and_sundays():
    for k in ("newer_first_buy",):
        assert np.datetime64(PLAN[k]).astype(object).weekday() == 0
    for k in ("older_ends", "newer_ends"):
        assert np.datetime64(PLAN[k]).astype(object).weekday() == 6
    assert day(PLAN["newer_first_buy"]) == day(PLAN["older_ends"]) + 1


def test_names_left_out():
    listed = {"BTC": 0, "ETH": 1, "J": 2, "BNB": 3}
    for bad in ("USDC", "UST", "PAXG", "BTCUP", "ETHDOWN", "BNBBULL", "BEAR", "WBTC"):
        assert not engine.is_coin(bad, listed)
    for good in ("BTC", "LUNA", "SYRUP", "PUMP", "SUPER", "FTT"):
        assert engine.is_coin(good, listed)
    assert engine.is_coin("JUP", {"BTC": 0})


def test_company_shares_are_left_out():
    t = made_up(start="2024-06-01", days=900)
    t["names"] = t["names"].astype("U9")
    t["names"][5], t["names"][6] = "SNDKB", "ARB"
    for k in "ocv":
        t[k][:760, 5] = np.nan
    p = engine.Prices(t)
    assert p.stocks[5] and not p.stocks[6] and 5 not in p.biggest(890) and 6 in p.biggest(890)


def test_a_pegged_coin_under_any_name_is_left_out():
    t = made_up()
    t["c"][:, 5] = 1 + 0.0005 * np.sin(np.arange(len(t["c"])))
    p = engine.Prices(t)
    assert 5 not in p.biggest(400) and 4 in p.biggest(400)


def test_the_15_are_the_most_traded_at_that_time():
    t = made_up()
    t["v"][600:, 20] = 5e9
    p = engine.Prices(t)
    assert 20 not in p.biggest(600 + 30) and p.biggest(600 + 60)[0] == 20     # middle of 90 days
    assert len(p.biggest(400)) == 15 and p.btc in p.biggest(400)


def test_no_look_ahead():
    t = made_up(keep=0.004)
    p = engine.Prices(t)
    i = p.row(day("2022-05-01"))
    before = (list(p.biggest(i)), engine.strongest(p, **ALL)(i), p.rising(i))
    for k in "ocv":
        t[k][i + 1:] *= np.random.default_rng(3).uniform(0.1, 9, t[k][i + 1:].shape)
    q = engine.Prices(t)
    assert before == (list(q.biggest(i)), engine.strongest(q, **ALL)(i), q.rising(i))


def test_new_and_returning_coins_wait_90_days():
    t = made_up()
    for k in "ocv":
        t[k][500:510, 3] = np.nan
    p = engine.Prices(t)
    assert 3 in p.biggest(499) and 3 not in p.biggest(520) and 3 not in p.biggest(598) and 3 in p.biggest(599)


def test_cash_when_bitcoin_falls():
    t = made_up()
    n = len(t["c"])
    t["c"][:, 0] = 100 * np.exp(-0.002 * np.arange(n))
    p = engine.Prices(t)
    a = engine.account(p, engine.strongest(p, **ALL), 3, FIRST, LAST)
    assert np.allclose(a["value"], PLAN["start_money"]) and a["earned"].sum() == 0


def test_btc_only_account_equals_holding_btc():
    p = engine.Prices(made_up())
    a = engine.account(p, engine.just_btc(p, False), 1, FIRST, LAST)
    assert np.allclose(a["value"], engine.hold_btc(p, FIRST, LAST), rtol=1e-5)


def test_money_adds_up_and_costs_hurt():
    p = engine.Prices(made_up(keep=0.002))
    c = engine.strongest(p, **ALL)
    a, dear, free = (engine.account(p, c, 3, FIRST, LAST, factor=f) for f in (1, 2, 0))
    assert a["value"][-1] == pytest.approx(PLAN["start_money"] + a["earned"].sum(), rel=1e-9)
    assert dear["value"][-1] < a["value"][-1] < free["value"][-1]
    assert sum(s["costs"] for s in free["seen"]) == 0


def test_costs_by_hand():
    p = engine.Prices(made_up())
    j, w = 7, p.row(day(FIRST))
    v, _, seen = engine.group(p, lambda i: [j], 1, [w], w + 5, money=100.0)
    assert v[0] == pytest.approx(100 / 1.0035 * p.c[w, j] / p.o[w, j], rel=1e-5)
    assert seen["costs"] == pytest.approx(100 * 0.0035 / 1.0035, rel=1e-4)


def test_a_coin_that_dies_costs_money():
    t = made_up()
    w = int(day(FIRST) - t["day"][0])
    t["c"][w + 9, 7] = t["o"][w + 9, 7] * 0.01
    for k in "ocv":
        t[k][w + 10:, 7] = np.nan
    p = engine.Prices(t)
    v, _, seen = engine.group(p, lambda i: [7], 1, [w], w + 20, money=100.0, factor=0.0)
    assert v[-1] == pytest.approx(100 * p.c[w + 9, 7] * 0.9 / p.o[w, 7])
    assert seen["stopped"] == [("C05", int(p.day[w + 10]))]
    assert engine.growth(p, 7, w, w + 28, w + 40) == pytest.approx(v[-1] / 100)


def test_random_accounts_use_the_same_arithmetic():
    """Picking 15 of 15 at random is holding all 15, so both programs must agree."""
    t = made_up()
    for k in "ocv":
        t[k][700:, 4] = np.nan
    p = engine.Prices(t)
    a = engine.account(p, engine.everything(p, True), 15, FIRST, LAST, factor=0.0)["value"][-1]
    r = engine.random_picks(p, 15, FIRST, LAST, np.random.default_rng(1), 3)
    assert np.allclose(r, a, rtol=1e-9)


def test_each_choice_is_held_four_weeks_and_one_group_moves_a_week():
    p = engine.Prices(made_up())
    a = engine.account(p, engine.everything(p, False), 15, FIRST, LAST)
    starts = [[d for d, _ in s["picks"]] for s in a["seen"]]
    later = [np.diff(s[1:]) for s in starts]
    assert all((x == 28).all() for x in later)
    assert sorted(s[1] - s[0] for s in starts) == [7, 14, 21, 28]


def fake_older(setting):
    fig = dict(rule=dict(final=2000.0), btc=dict(final=1500.0))
    return dict(picked=setting, first_buy="2018-10-01", last_day="2022-01-02", tries=[dict(setting=setting, **fig)])


def test_luck_alone_rarely_passes_and_a_real_edge_does():
    share, verdicts = [], []
    for seed in range(8):
        t = made_up(seed, days=2100, start="2021-03-01")
        out = run.judge(run.cut(t, PLAN["newer_ends"]), fake_older(PLAN["settings"][0]))
        share.append(out["figures"]["checks"]["random_share_as_good"])
        verdicts.append(out["verdict"])
    assert 0.15 < np.mean(share) < 0.85 and verdicts.count("YES") <= 1
    t = made_up(5, days=2100, start="2021-03-01", keep=0.004)
    out = run.judge(run.cut(t, PLAN["newer_ends"]), fake_older(PLAN["settings"][0]))
    assert out["marks"]["better than at least 95% of random picks"]
    assert out["marks"]["ended with more than holding Bitcoin"]
    json.dumps(out)
    assert "The marks" in run.page(out, fake_older(PLAN["settings"][0]))


def test_drops_and_years():
    assert stats.worst_drop(np.array([120.0, 60, 90]), 100) == pytest.approx(0.5)
    d = np.arange(day("2022-12-30"), day("2023-01-03"))
    assert stats.yearly_lead(np.array([1.0, 1, 2, 2]), np.zeros(4), d) == {2022: 2.0, 2023: 4.0}


def zipped(rows):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.csv", rows)
    return b.getvalue()


def test_reading_files_in_both_time_units():
    a = f"{18262 * 86_400_000},1,2,0.5,1.5,10,0,15,3,0,0,0\n"
    b = f"open_time,open\n{20100 * 86_400_000_000},1,2,0.5,1.7,10,0,17,3,0,0,0\n"
    assert sources.read(zipped(a)) == [(18262, 1.0, 1.5, 15.0)]
    assert sources.read(zipped(b)) == [(20100, 1.0, 1.7, 17.0)]


def test_listing_reads_every_page():
    x = ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Prefix>a/</Prefix>'
         '<IsTruncated>{}</IsTruncated>{}<CommonPrefixes><Prefix>{}</Prefix></CommonPrefixes></ListBucketResult>')
    pages = [x.format("true", "<NextMarker>a/b/</NextMarker>", "a/b/"), x.format("false", "", "a/c/")]
    assert sources.listing("a/", lambda url: pages.pop(0))[0] == ["a/b/", "a/c/"]
    assert not pages


def test_first_monday():
    p = engine.Prices(made_up())
    assert np.datetime64(run.first_monday(p)).astype(object).weekday() == 0
