"""python -m coins15.run prices   downloads and checks the prices (the rule is not run)
python -m coins15.run older    tries the four settings on the older prices and picks one
python -m coins15.run newer    tests the picked setting on the newer prices, once"""
import datetime
import json
import sys

import numpy as np

from . import engine, sources, stats
from .plan import HERE, PLAN, day, fingerprint, text

CACHE, OUT = HERE.parent / "cache", HERE / "results"


def save(name, data):
    made = f"{datetime.datetime.now(datetime.UTC):%Y-%m-%d %H:%M} UTC"
    (OUT / name).write_text(json.dumps(dict(made=made, fingerprint=fingerprint(), **data), indent=1) + "\n")


def cut(t, last):
    """Prices up to a date only, so a test can't see past it."""
    keep = t["day"] <= day(last)
    return dict(names=t["names"], day=t["day"][keep], **{k: t[k][keep] for k in "ocv"})


def first_monday(p):
    """The first Monday with 15 coins to choose from and enough Bitcoin history."""
    for d in range(int(p.day[0]) + PLAN["btc_average_days"], int(p.day[-1])):
        if (d + 3) % 7 == 0 and len(p.biggest(p.row(d) - 1)) == PLAN["coins"]:      # day 0 was a Thursday
            return text(d)
    raise SystemExit("There are never 15 coins to choose from.")


def spans(t):
    old = cut(t, PLAN["older_ends"])
    p = engine.Prices(old)
    return p, first_monday(p)


def prices():
    t = sources.load(CACHE)
    p = engine.Prices(cut(t, PLAN["newer_ends"]))
    start, last = first_monday(p), day(PLAN["newer_ends"])
    mondays = range(day(start), last + 1, 7)
    seen, jumps, stops, near = {}, [], [], {}
    for d in mondays:
        i = p.row(d) - 1
        for j in p.biggest(i, 25)[PLAN["coins"]:]:
            near.setdefault(str(text(d))[:4], set()).add(str(p.names[j]))
        for j in p.biggest(i):
            y = str(text(d))[:4]
            seen.setdefault(y, {}).setdefault(str(p.names[j]), 0)
            seen[y][str(p.names[j])] += 1
            for k in range(i + 1, min(i + 8, len(p.day))):
                if np.isnan(p.c[k, j]):
                    stops.append(f"{p.names[j]} {text(p.day[k])}")
                    break
                step = p.o[k, j] / p.c[k - 1, j]
                if not 0.8 < step < 1.25:
                    jumps.append(f"{p.names[j]} {text(p.day[k])} opened at {step:.3f} times the last close")
    ends = {n: int(np.flatnonzero(~np.isnan(p.c[:, j]))[-1]) for j, n in enumerate(p.names)
            if (~np.isnan(p.c[:, j])).any()}
    compare = {}
    for coin in ("BTC", "ETH", "LTC", "ADA", "SOL", "DOGE"):
        try:
            other = sources.coinbase(coin, start, PLAN["newer_ends"])
            gaps = np.array([p.c[p.row(d), p.at[coin]] / x - 1 for d, x in other.items()
                             if 0 <= p.row(d) < len(p.day)])
            gaps = np.abs(gaps[~np.isnan(gaps)])
            compare[coin] = dict(days=len(gaps), usual_gap_pct=round(100 * float(np.median(gaps)), 3),
                                 worst_gap_pct=round(100 * float(gaps.max()), 2))
        except Exception as e:                                    # a check, not a source for the test
            compare[coin] = f"not compared: {type(e).__name__} {e}"
    out = dict(coins_found=len(p.names), coins_that_stopped_before_the_end=sum(e < len(p.day) - 1 for e in ends.values()),
               first_day=text(p.day[0]), last_day=text(p.day[-1]), first_buy=start,
               btc_days_missing=[text(d) for d in p.day[np.isnan(p.c[:, p.btc])]],
               compared_with_coinbase=compare,
               stopped_while_among_the_15=sorted(set(stops)), overnight_jumps_among_the_15=sorted(set(jumps)),
               weeks_among_the_15={y: dict(sorted(v.items(), key=lambda x: -x[1])) for y, v in seen.items()},
               places_16_to_25={y: sorted(v) for y, v in near.items()},
               newest_names=sorted(str(n) for j, n in enumerate(p.names)
                                   if np.flatnonzero(~np.isnan(p.c[:, j]))[:1].sum() > p.row("2025-06-01")),
               taken_as_company_shares=[str(n) for n, x in zip(p.names, p.stocks) if x],
               left_out=[str(n) for n, ok in zip(p.names, p.allowed) if not ok])
    save("prices.json", out)
    print(json.dumps(out, indent=1))


def lines(p, first, last, setting):
    """Every account to compare, over the same days."""
    s, k = setting, PLAN["coins"]
    acc = lambda choose, hold, **kw: engine.account(p, choose, hold, first, last, **kw)
    return dict(rule=acc(engine.strongest(p, **s), s["hold"]),
                equal=acc(engine.everything(p, False), k), equal_cash=acc(engine.everything(p, True), k),
                btc_cash=acc(engine.just_btc(p, True), 1))


def report(p, first, last, setting):
    money, days = PLAN["start_money"], p.day[p.row(first):p.row(last) + 1]
    btc, x = engine.hold_btc(p, first, last), lines(p, first, last, setting)
    fig = {k: stats.summary(v["value"], money, days) for k, v in x.items()}
    fig["btc"] = stats.summary(btc, money, days)
    lead = stats.log_steps(x["rule"]["value"], money) - stats.log_steps(btc, money)
    r = x["rule"]
    earned = {str(p.names[j]): round(float(r["earned"][j]), 2) for j in np.argsort(-r["earned"]) if r["earned"][j]}
    n, sets = PLAN["groups"], [q for s in r["seen"] for _, q in s["picks"]]
    fig["about_the_rule"] = dict(
        choices=len(sets), choices_in_cash=sum(not q for q in sets), coins_used=len({c for q in sets for c in q}),
        costs=round(sum(s["costs"] for s in r["seen"]), 2),
        traded_per_choice=round(float(np.mean([s["traded"] / len(s["picks"]) for s in r["seen"]])), 2),
        stopped_trading_while_held=sorted({f"{c} {text(d)}" for s in r["seen"] for c, d in s["stopped"]}),
        earned_by_coin=earned, groups_final=[round(float(g[-1]), 2) for g in r["groups"]],
        lead_by_year={k: round(v, 3) for k, v in stats.yearly_lead(lead, 0 * lead, days).items()},
        yearly_lead_this_much_history_can_show_pct=stats.lead_needed(stats.weekly(lead)))
    return fig, x, btc, lead, days


def older():
    if (OUT / "newer.json").exists():
        sys.exit("The newer prices were already opened, so the older test is closed.")
    p, first = spans(sources.load(CACHE))
    tries = []
    for s in PLAN["settings"]:
        fig = report(p, first, PLAN["older_ends"], s)[0]
        tries.append(dict(setting=s, **fig))
        print(s, fig["rule"], flush=True)
    pick = max(tries, key=lambda t: t["rule"]["sharpe"])
    print("picked", pick["setting"], "| holding BTC", pick["btc"])
    save("older.json", dict(first_buy=first, last_day=PLAN["older_ends"], tries_so_far=len(tries),
                            picked=pick["setting"], tries=tries))


def newer():
    if (OUT / "newer.json").exists():
        sys.exit("The newer prices were already opened. They open once.")
    before = json.loads((OUT / "older.json").read_text())
    if before["fingerprint"] != fingerprint():
        sys.exit("The plan or the code changed after the older prices were tested. Stopping.")
    out = judge(cut(sources.load(CACHE), PLAN["newer_ends"]), before)
    save("newer.json", out)
    (OUT / "RESULTS.md").write_text(page(out, before))


def judge(t, before):
    p, rng, need = engine.Prices(t), np.random.default_rng(PLAN["seed"]), PLAN["pass"]
    first, last, s, money = PLAN["newer_first_buy"], PLAN["newer_ends"], before["picked"], PLAN["start_money"]
    fig, x, btc, lead, days = report(p, first, last, s)
    rule, years = x["rule"], stats.yearly_lead(lead, 0 * lead, days)
    choose, final = engine.strongest(p, **s), float(rule["value"][-1])

    free = engine.account(p, choose, s["hold"], first, last, factor=0.0)["value"][-1]
    chance = engine.random_picks(p, s["hold"], first, last, rng, PLAN["random_sets"])
    best = str(p.names[int(np.argmax(rule["earned"]))])
    q = engine.Prices(t, banned=(best,))
    without = engine.account(q, engine.strongest(q, **s), s["hold"], first, last)["value"][-1]
    f, d = need["stress_cost_factor"], need["extra_delay_days"]
    dear = engine.account(p, choose, s["hold"], first, last, factor=f)["value"][-1]
    dear_btc = engine.hold_btc(p, first, last, factor=f)[-1]
    late = engine.account(p, choose, s["hold"], first, last, delay=d)["value"][-1]
    late_btc = engine.hold_btc(p, first, last, delay=d)[-1]
    end_btc, old = float(btc[-1]), next(y for y in before["tries"] if y["setting"] == s)
    part = money / PLAN["groups"]

    fig["checks"] = dict(
        years_ahead=sum(v > 0 for v in years.values()), years=len(years),
        lead_without_best_year=round(sum(years.values()) - max(years.values()), 3),
        best_coin=best, final_without_best_coin=round(float(without), 2),
        final_before_costs=round(float(free), 2), random_middle=round(float(np.median(chance)), 2),
        random_share_as_good=round(float((chance >= free).mean()), 4),
        reshuffles_ahead=round(stats.reshuffled_ahead(stats.weekly(lead), rng), 4),
        final_double_costs=round(float(dear), 2), btc_double_costs=round(float(dear_btc), 2),
        final_day_late=round(float(late), 2), btc_day_late=round(float(late_btc), 2),
        groups_ahead=sum(float(g[-1]) / part > end_btc / money for g in rule["groups"]))
    c = fig["checks"]
    marks = {
        "ended with more than holding Bitcoin": final > end_btc,
        "ended with more than Bitcoin with the same cash rule": final > x["btc_cash"]["value"][-1],
        "ended with more than holding all 15 equally": final > x["equal"]["value"][-1],
        "worst drop no deeper than Bitcoin's": fig["rule"]["worst_drop_pct"] <= fig["btc"]["worst_drop_pct"],
        "ahead of Bitcoin in at least 3 of the 5 years": c["years_ahead"] >= need["min_years_ahead"],
        "still ahead of Bitcoin without its best year": c["lead_without_best_year"] > 0,
        "still ahead of Bitcoin without its best coin": without > end_btc,
        "better than at least 95% of random picks": c["random_share_as_good"] <= need["max_random_share"],
        "still ahead of Bitcoin at double costs": dear > dear_btc,
        "still ahead of Bitcoin when it trades a day late": late > late_btc,
        "at least 3 of the 4 groups ahead of Bitcoin": c["groups_ahead"] >= need["min_groups_ahead"],
        "ahead of Bitcoin on the older prices too": old["rule"]["final"] > old["btc"]["final"],
        "lead unlikely to be luck": c["reshuffles_ahead"] >= need["min_reshuffles_ahead"],
    }
    marks = {k: bool(v) for k, v in marks.items()}
    missed = [k for k, v in marks.items() if not v]
    verdict = "YES" if not missed else "NOT PROVEN" if missed == ["lead unlikely to be luck"] else "NO"

    # For information only: none of this can change the verdict or the picked setting.
    others = [dict(setting=o, **stats.summary(engine.account(p, engine.strongest(p, **o), o["hold"], first, last)["value"],
                                              money, days)) for o in PLAN["settings"] if o != s]
    today = {str(p.names[j]) for j in p.biggest(len(p.day) - 1)}
    b = engine.Prices(t, only=today | {"BTC"})
    biased = engine.account(b, engine.strongest(b, **s), s["hold"], first, last)["value"][-1]
    after = days >= day("2024-04-01")
    steps = {k: stats.log_steps(v, money)[after].sum() for k, v in (("rule", rule["value"]), ("btc", btc))}
    info = dict(other_settings=others, with_todays_15_only=round(float(biased), 2), todays_15=sorted(today),
                since_april_2024_pct={k: round(100 * float(np.expm1(v)), 1) for k, v in steps.items()},
                latest_choice=[s["picks"][-1] for s in rule["seen"]])
    return dict(first_buy=first, last_day=last, setting=s, verdict=verdict, marks=marks, figures=fig, information=info)


def page(out, before):
    f, c, i, s = out["figures"], out["figures"]["checks"], out["information"], out["setting"]
    usd = lambda v: f"${v:,.0f}"
    rows = [("**The rule**", "rule"), ("Holding Bitcoin", "btc"), ("Bitcoin with the same cash rule", "btc_cash"),
            ("Holding all 15 equally", "equal"), ("All 15 with the same cash rule", "equal_cash")]
    years = list(f["rule"]["by_year_pct"])
    old = next(t for t in before["tries"] if t["setting"] == s)
    word = {"YES": "Yes. It beat holding Bitcoin on every mark.", "NO": "No. It missed at least one mark that it had to meet.",
            "NOT PROVEN": "Not proven. It met every mark but one: the lead could still be luck."}[out["verdict"]]
    L = ["# Does holding the strongest of 15 big coins beat holding Bitcoin?", "", f"**{word}**", "",
         f"Newer prices, {out['first_buy']} to {out['last_day']}. Pretend money, $1,000 at the start, after costs. "
         f"The rule holds the {s['hold']} strongest coins over {s['back_days'] // 7} weeks, for 4 weeks at a time, "
         "and sits in cash when Bitcoin is under its 200-day average.", "",
         "| | $1,000 became | Worst drop | " + " | ".join(str(y) for y in years) + " |", "|---" * (3 + len(years)) + "|"]
    for name, k in rows:
        L.append(f"| {name} | {usd(f[k]['final'])} | {f[k]['worst_drop_pct']:.0f}% | "
                 + " | ".join(f"{f[k]['by_year_pct'][y]:+.0f}%" for y in years) + " |")
    L += ["", "## The marks, written down before the test", ""]
    L += [f"- {'Met' if ok else '**Missed**'}: {name}" for name, ok in out["marks"].items()]
    a = f["about_the_rule"]
    L += ["", "## The figures behind them", "",
          f"- **Random picks:** {100 * c['random_share_as_good']:.1f}% of {PLAN['random_sets']:,} accounts that picked at random "
          f"from the same coins on the same dates did as well. Before costs, the middle one ended at {usd(c['random_middle'])} "
          f"and the rule at {usd(c['final_before_costs'])}.",
          f"- **Without its best coin ({c['best_coin']}):** {usd(c['final_without_best_coin'])}.",
          f"- **At double costs:** {usd(c['final_double_costs'])}, against {usd(c['btc_double_costs'])} for Bitcoin.",
          f"- **Trading a day late:** {usd(c['final_day_late'])}, against {usd(c['btc_day_late'])} for Bitcoin.",
          f"- **Reshuffled histories that end ahead of Bitcoin:** {100 * c['reshuffles_ahead']:.0f}%.",
          f"- **Costs paid:** {usd(a['costs'])}. In cash for {a['choices_in_cash']} of {a['choices']} choices.",
          f"- **Stopped trading while held:** {', '.join(a['stopped_trading_while_held']) or 'none'}.",
          f"- **Older prices ({before['first_buy']} to {before['last_day']}):** the rule made {usd(old['rule']['final'])} "
          f"of $1,000, holding Bitcoin {usd(old['btc']['final'])}.",
          "", "## For information only", "",
          f"- **The trap this test avoids:** choosing only from the 15 biggest coins of {out['last_day']} would have shown "
          f"{usd(i['with_todays_15_only'])}. Nobody could have known that list in advance.",
          f"- **Since April 2024:** the rule {i['since_april_2024_pct']['rule']:+.0f}%, Bitcoin {i['since_april_2024_pct']['btc']:+.0f}%."]
    L += [f"- **The setting {o['setting']['hold']} coins over {o['setting']['back_days'] // 7} weeks:** {usd(o['final'])}, "
          f"worst drop {o['worst_drop_pct']:.0f}%. It wasn't picked, and can't be now." for o in i["other_settings"]]
    L += ["", f"This much history could only show a lead of about {a['yearly_lead_this_much_history_can_show_pct']:.0f}% a year or more. "
          "A smaller one would look like luck.", "",
          "A past result is never a promise. The plan is in [PLAN.md](../PLAN.md), every figure in newer.json.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    dict(prices=prices, older=older, newer=newer)[sys.argv[1]]()
