"""Downloads free prices and turns them into 1-minute bars. Raw files are deleted at once
and the bars stay in a private cache: no price file is ever saved in this project.

EURUSD, XAUUSD: HistData.com ticks (bid and ask). Its clock runs 5 hours behind London's, summer
time included (see CHANGES.md).
ETHUSD: Binance Vision ETHUSDT 1-minute candles (personal research, credit: Binance Vision).
"""
import datetime
import io
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from zoneinfo import ZoneInfo

import numpy as np

UA = {"User-Agent": "Mozilla/5.0 (compatible; price-research)"}
HD_PAGE = "https://www.histdata.com/download-free-forex-historical-data/?/ascii/tick-data-quotes/{}/{}/{}"
HD_FILE = "https://www.histdata.com/get.php"
BN = "https://data.binance.vision/data/spot/monthly/klines/{0}/1m/{0}-1m-{1}-{2:02d}.zip"
FIELDS = ("t", "o", "h", "l", "c", "s")   # minute since 1970 UTC, middle price OHLC, average spread


def get(url, data=None, headers=None, tries=5):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 451):
                raise                       # a refusal is an answer, not something to hammer
            err = e
        except Exception as e:              # timeouts, dropped connections
            err = e
        time.sleep(5 * 2 ** k)
    raise RuntimeError(f"no answer from {urllib.parse.urlsplit(url).netloc}: {err}")


def unzip_csv(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    return z.read(name)


def day_number(yyyymmdd):
    s = yyyymmdd
    iso = np.char.add(np.char.add(np.char.add(np.char.add(
        (s // 10000).astype("U4"), "-"), np.char.zfill((s // 100 % 100).astype("U2"), 2)), "-"),
        np.char.zfill((s % 100).astype("U2"), 2))
    return iso.astype("datetime64[D]").astype(np.int64)


def summer_minutes(day, zone="Europe/London"):
    """Minutes that this zone's clock is ahead of UTC at noon on a day (days since 1970)."""
    noon = datetime.datetime(1970, 1, 1, 12, tzinfo=ZoneInfo(zone)) + datetime.timedelta(days=int(day))
    return int(noon.utcoffset().total_seconds() // 60)


def ticks_to_bars(csv):
    """HistData line: 20240102 170000123,1.10425,1.10430,0"""
    a = np.fromstring(csv.replace(b",", b" ").decode("ascii"), sep=" ")
    if a.size % 5:
        raise ValueError("tick file has an unexpected shape")
    a = a.reshape(-1, 5)
    ok = (a[:, 2] > 0) & (a[:, 3] >= a[:, 2])
    a = a[ok]
    days, inv = np.unique(a[:, 0].astype(np.int64), return_inverse=True)
    hms = a[:, 1].astype(np.int64) // 1000
    london = day_number(days)[inv] * 1440 + hms // 10000 * 60 + hms // 100 % 100 + 300
    day, inv = np.unique(london // 1440, return_inverse=True)
    minute = london - np.array([summer_minutes(d) for d in day])[inv]                    # to UTC
    order = np.argsort(minute, kind="stable")
    minute, mid, spr = minute[order], (a[order, 2] + a[order, 3]) / 2, a[order, 3] - a[order, 2]
    t, start, n = np.unique(minute, return_index=True, return_counts=True)
    return dict(t=t, o=mid[start], h=np.maximum.reduceat(mid, start), l=np.minimum.reduceat(mid, start),
                c=mid[start + n - 1], s=np.add.reduceat(spr, start) / n)


def klines_to_bars(csv):
    rows = [r.split(b",")[:6] for r in csv.split() if r[:1].isdigit()]
    a = np.array(rows, dtype=float)
    ts = a[:, 0].astype(np.int64)
    ts = np.where(ts > 10 ** 14, ts // 1000, ts) // 60000      # newer files count in microseconds
    keep = a[:, 5] > 0
    return dict(t=ts[keep], o=a[keep, 1], h=a[keep, 2], l=a[keep, 3], c=a[keep, 4],
                s=np.zeros(int(keep.sum())))


def histdata(pair, y, m):
    page = HD_PAGE.format(pair.lower(), y, m)
    html = get(page).decode("utf-8", "replace")
    tag = re.search(r'<input[^>]*id="tk"[^>]*>', html)
    token = re.search(r'value="([^"]+)"', tag.group(0)) if tag else None
    if not token:
        raise RuntimeError(f"HistData offers no file for {pair} {y}-{m:02d}")
    form = {"tk": token.group(1), "date": y, "datemonth": f"{y}{m:02d}", "platform": "ASCII",
            "timeframe": "T", "fxpair": pair}
    raw = get(HD_FILE, urllib.parse.urlencode(form).encode(), {"Referer": page})
    time.sleep(2)                                              # one file at a time, with a pause
    return ticks_to_bars(unzip_csv(raw))


def month(market, y, m, cache):
    f = cache / f"{market}-{y}-{m:02d}.npz"
    if not f.exists():
        bars = histdata(market, y, m) if market != "ETHUSD" else klines_to_bars(
            unzip_csv(get(BN.format("ETHUSDT", y, m))))
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **bars)
        tmp.rename(f)
    with np.load(f) as z:
        return {k: z[k] for k in FIELDS}


def load(market, span, cache):
    parts = [month(market, y, m, cache) for y, m in span]
    out = {k: np.concatenate([p[k] for p in parts]) for k in FIELDS}
    _, first = np.unique(out["t"], return_index=True)
    return {k: v[first] for k, v in out.items()}
