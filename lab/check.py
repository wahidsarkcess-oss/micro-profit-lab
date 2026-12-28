"""Looks at the prices themselves before any strategy does: gaps, spreads, and a second source."""
import csv
import io
import json

import numpy as np

from . import sources

ECB = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?format=csvdata&startPeriod={}&endPeriod={}"
CB = "https://api.exchange.coinbase.com/products/ETH-USD/candles?granularity=86400&start={}&end={}"


def compare(p, days, other, minute):
    """Our price at that minute of the day against the other source's, in percent."""
    want = np.array(days) * 1440 + np.array(minute)
    k = np.searchsorted(p["t"], want)
    k = np.minimum(k, len(p["t"]) - 1)
    ok = np.abs(p["t"][k] - want) <= 5
    d = 100 * (p["o"][k] / np.array(other) - 1)[ok]
    return dict(days=int(ok.sum()), middle_gap_pct=round(float(np.median(np.abs(d))), 4),
                worst_1_in_20_pct=round(float(np.percentile(np.abs(d), 95)), 4)) if ok.any() else dict(days=0)


def number(d):
    return int(np.datetime64(d, "D").astype(int))


def second_source(market, p, span, cache):
    a, b = f"{span[0][0]}-{span[0][1]:02d}-01", f"{span[-1][0]}-{span[-1][1]:02d}-28"
    if market == "EURUSD":
        rows = list(csv.DictReader(io.StringIO(sources.get(ECB.format(a, b)).decode())))
        rows = [r for r in rows if r["OBS_VALUE"] not in ("", "NaN")]
        d, v = [number(r["TIME_PERIOD"]) for r in rows], [float(r["OBS_VALUE"]) for r in rows]
        # The ECB takes its rate at 14:10 in Frankfurt. An hour off would show up as a bigger gap.
        true = np.array([850 - sources.summer_minutes(x, "Europe/Berlin") for x in d])
        out, year = {}, np.array(d).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
        for n, shift in (("at its own time", 0), ("an hour earlier", -60), ("an hour later", 60)):
            out["European Central Bank, " + n] = compare(p, d, v, true + shift)
        summer = true == 730
        for n, k in (("summer", summer), ("winter", ~summer), *((int(y), year == y) for y in np.unique(year))):
            i = np.flatnonzero(k)
            out[f"European Central Bank, {n}"] = compare(p, np.array(d)[i], np.array(v)[i], true[i])
        return out
    if market == "ETHUSD":
        d, v, x, end = [], [], number(a), number(b)
        while x < end:
            y = min(x + 299, end)
            for r in json.loads(sources.get(CB.format(np.datetime64(x, "D"), np.datetime64(y, "D")))):
                d.append(r[0] // 86400)
                v.append(r[3])                       # that day's opening price
            x = y + 1
        return {"Coinbase, daily open": compare(p, d, v, 0)}
    d, v = [], []
    for y, m in span:
        if (y, m) < (2020, 9):
            continue
        q = sources.klines_to_bars(sources.unzip_csv(sources.get(sources.BN.format("PAXGUSDT", y, m))))
        for i in np.flatnonzero(q["t"] % 1440 == 900):
            d.append(int(q["t"][i] // 1440))
            v.append(float(q["o"][i]))
    return {"PAX Gold on Binance, 15:00 UTC (a coin backed by gold, so it can drift)": compare(p, d, v, 900)}


def report(market, p, span, cache):
    t, weekday, hour = p["t"], (p["t"] // 1440 + 3) % 7, p["t"] % 1440 // 60
    gap = np.diff(t)
    fx = market != "ETHUSD"
    inside = gap[(gap > 5) & (gap < 1440 if fx else True)]
    out = dict(minutes=len(t), first=str(np.datetime64(int(t[0]), "m")), last=str(np.datetime64(int(t[-1]), "m")),
               gaps_over_5_minutes=int(len(inside)), longest_gap_minutes=int(gap.max()),
               lowest=float(p["l"].min()), highest=float(p["h"].max()),
               largest_1_minute_jump_pct=round(float(100 * np.abs(np.diff(np.log(p["c"]))).max()), 2),
               bad_bars=int(((p["h"] < p["l"]) | (p["o"] > p["h"]) | (p["o"] < p["l"])).sum()))
    if fx:
        opened = np.flatnonzero(gap > 1440) + 1
        ny = [int(t[k] % 1440 + sources.summer_minutes(t[k] // 1440, "America/New_York")) % 1440 // 60 for k in opened]
        h, n = np.unique(ny, return_counts=True)
        out["week_opens_at_new_york_hour"] = {int(a): int(b) for a, b in zip(h, n)}
        day = (hour >= 7) & (hour < 20) & (weekday < 5)
        out["source_spread_daytime"] = float(np.median(p["s"][day]))
        out["source_spread_21_to_23_utc"] = float(np.median(p["s"][(hour >= 21) & (hour < 23)]))
    try:
        out["second_source"] = second_source(market, p, span, cache)
    except Exception as e:
        out["second_source"] = f"could not be read: {type(e).__name__}: {e}"[:200]
    return out
