"""python -m lab.run prices   downloads the prices and checks them (no strategy is run)
python -m lab.run older    tries every setting on the older prices and picks one per pair
python -m lab.run unseen   opens the unseen prices, once"""
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np

from . import check, engine, sources, stats, strategies
from .plan import PLAN, ROOT, fingerprint, months

CACHE, OUT = ROOT / "cache", ROOT / "results"


def save(name, data):
    data = dict(made=f"{datetime.datetime.now(datetime.UTC):%Y-%m-%d %H:%M} UTC", fingerprint=fingerprint(), **data)
    (OUT / name).write_text(json.dumps(data, indent=1) + "\n")


def pairs():
    return [(s, m) for m in PLAN["markets"] for s in PLAN["strategies"]]


def stretch(market, name, cost_factor=1.0, p=None):
    """Prices for a stretch, with two earlier months to warm up the indicators where they exist."""
    span = months(PLAN[name])
    first = int(np.datetime64(f"{span[0][0]}-{span[0][1]:02d}-01", "m").astype(np.int64))
    if name == "unseen":
        span = months(PLAN["older"])[-2:] + span
    p = p or sources.load(market, span, CACHE)
    return engine.Market(market, p, strategies.frame(p), cost_factor, first)


def play(mk, strategy, setting):
    return engine.run(mk, *strategies.RULES[strategy](mk.p, mk.f, **setting))


def figures(mk, trades, refused):
    pnl, i = np.array([t[3] for t in trades]), np.array([t[0] for t in trades], int)
    out = stats.summary(pnl, mk.day[i])
    year = mk.day[i].astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    out["by_year"] = {int(y): dict(trades=int((year == y).sum()), net=round(float(pnl[year == y].sum()), 2))
                      for y in np.unique(year)}
    out["ended_by"] = {h: sum(t[5] == h for t in trades) for h in ("target", "stop", "time")}
    out["refused"] = refused
    if trades:
        k = np.array([t[4] for t in trades], int)
        out["average_cost"] = round(float(np.mean([mk.cost[t[0]] * t[2] for t in trades])), 4)
        out["average_minutes"] = round(float(np.mean(mk.p["t"][k] - mk.p["t"][i] + 1)), 1)
        out["average_size"] = round(float(np.mean([t[2] for t in trades])), 4)
    return out


def prices():
    data = {}
    for market in PLAN["markets"]:
        for y, m in months([PLAN["older"][0], PLAN["unseen"][1]]):
            t0 = time.time()
            fresh = not (CACHE / f"{market}-{y}-{m:02d}.npz").exists()
            sources.month(market, y, m, CACHE)
            if fresh:
                print(f"{market} {y}-{m:02d} {time.time() - t0:.0f}s", flush=True)
        span = months([PLAN["older"][0], PLAN["unseen"][1]])
        data[market] = check.report(market, sources.load(market, span, CACHE), span, CACHE)
        print(json.dumps({market: data[market]}, indent=1), flush=True)
    save("prices.json", dict(markets=data))


def older():
    out = {}
    for market in PLAN["markets"]:
        mk = stretch(market, "older")
        for s, settings in PLAN["strategies"].items():
            tries = [dict(setting=x, **figures(mk, *play(mk, s, x))) for x in settings]
            enough = [t for t in tries if t["trades"] >= PLAN["pick_min_trades"]]
            pick = max(enough, key=lambda t: t["average"]) if enough else max(tries, key=lambda t: t["trades"])
            out[f"{s} {market}"] = dict(picked=pick["setting"], tries=tries)
            print(s, market, pick["setting"], pick["trades"], round(pick["net"], 2), flush=True)
    save("older.json", dict(tries=sum(len(v["tries"]) for v in out.values()), pairs=out))


def unseen():
    if (OUT / "unseen.json").exists():
        sys.exit("The unseen prices were already opened. They open once.")
    before = json.loads((OUT / "older.json").read_text())
    if before["fingerprint"] != fingerprint():
        sys.exit("The plan or the code changed after the older prices were tested. Stopping.")
    rng, out = np.random.default_rng(PLAN["seed"]), {}
    for market in PLAN["markets"]:
        mk = stretch(market, "unseen")
        hard = stretch(market, "unseen", PLAN["pass"]["stress_cost_factor"], mk.p)
        for s in PLAN["strategies"]:
            old = before["pairs"][f"{s} {market}"]
            trades, refused = play(mk, s, old["picked"])
            fig = figures(mk, trades, refused)
            if trades:
                pnl = np.array([t[3] for t in trades])
                fig["luck"] = stats.chance_of_luck(pnl, mk.week[[t[0] for t in trades]], rng)
                rnd = stats.random_entries(mk, trades, rng, PLAN["random_sets"])
                fig["random_average"] = float(rnd.mean())
                fig["random_share_as_good"] = float((rnd >= pnl.mean()).mean())
            else:
                fig.update(luck=1.0, random_average=None, random_share_as_good=1.0)
            fig["net_with_higher_costs"] = figures(hard, *play(hard, s, old["picked"]))["net"]
            fig["older_net"] = next(t["net"] for t in old["tries"] if t["setting"] == old["picked"])
            fig["setting"] = old["picked"]
            out[f"{s} {market}"] = fig
            print(s, market, fig["trades"], round(fig["net"], 2), flush=True)
    for fig, p in zip(out.values(), stats.holm([f["luck"] for f in out.values()])):
        fig["luck_adjusted"] = p
        fig["marks"] = marks(fig)
        fig["passed"] = all(fig["marks"].values())
    save("unseen.json", dict(pairs=out))
    (OUT / "RESULTS.md").write_text(page(out))


def marks(f):
    p = PLAN["pass"]
    return {
        "enough trades": f["trades"] >= p["min_unseen_trades"],
        "made money after costs": f["net"] > 0,
        "unlikely to be luck": f["luck_adjusted"] <= p["max_adjusted_p"],
        "profit factor": (f["profit_factor"] or 0) > p["min_profit_factor"],
        "better than random entries": f["random_share_as_good"] <= p["max_random_share"],
        "drawdown under the account stop": f["max_drawdown"] < p["max_drawdown"],
        "still made money with 1.5 times the costs": f["net_with_higher_costs"] > 0,
        "made money in two of the three years": sum(y["net"] > 0 for y in f["by_year"].values()) >= p["min_good_years"],
        "made money on the older prices too": f["older_net"] > 0,
    }


def page(out):
    pc = lambda x: "-" if x is None else f"{100 * x:.1f}%"
    usd = lambda x: "-" if x is None else f"{'-' if x < 0 else ''}${abs(x):.2f}"
    L = ["# Results on unseen prices", "",
         f"January 2024 to November 2026. Pretend trades on past prices, $1 risk each, after costs. "
         f"{sum(f['passed'] for f in out.values())} of {len(out)} passed.", "",
         "| Strategy | Market | Pass? | Trades | Won | Needed to break even | Result | Random entries, per trade | This, per trade |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, f in out.items():
        s, m = k.split(" ")
        L.append(f"| {s} | {m} | {'YES' if f['passed'] else 'NO'} | {f['trades']} | {pc(f['win_rate'])} | "
                 f"{pc(f['break_even'])} | {usd(f['net'])} | {f['random_average'] or 0:+.3f} | {f['average']:+.3f} |")
    L += ["", "## Which marks each one missed", ""]
    for k, f in out.items():
        miss = [n for n, ok in f["marks"].items() if not ok]
        L.append(f"- **{k}:** {', '.join(miss) if miss else 'none'}")
    L += ["", "A past result is never a promise. The rules and marks were written down first: see PLAN.md.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True)
    dict(prices=prices, older=older, unseen=unseen)[sys.argv[1]]()
