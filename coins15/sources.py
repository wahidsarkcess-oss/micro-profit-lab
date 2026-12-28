"""Downloads Binance's public daily prices of every coin it ever listed against USDT, also those
it later removed. No account and no key. Prices stay in the cache: none is saved in this project."""
import csv
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .plan import PLAN, day

LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
FILES = "https://data.binance.vision/"
ROOT = "data/spot/monthly/klines/"
COINBASE = "https://api.exchange.coinbase.com/products/{}-USD/candles?granularity=86400&start={}&end={}"
NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
UA = {"User-Agent": "Mozilla/5.0 (compatible; price-research)"}


def get(url, tries=5):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 451):
                raise                       # a refusal is an answer
            err = e
        except OSError as e:
            err = e
        time.sleep(2 ** (k + 1))
    raise RuntimeError(f"no answer from {urllib.parse.urlsplit(url).netloc}: {err}")


def listing(prefix, fetch=get):
    """(folders, files) directly under a prefix."""
    folders, files, after = [], [], ""
    while True:
        q = urllib.parse.urlencode({"delimiter": "/", "prefix": prefix, "marker": after})
        x = ET.fromstring(fetch(f"{LIST}?{q}"))
        folders += [e.text for e in x.iter(f"{NS}Prefix") if e.text and e.text != prefix]
        files += [e.text for e in x.iter(f"{NS}Key")]
        if (x.findtext(f"{NS}IsTruncated") or "false") != "true":
            return folders, files
        nxt = x.findtext(f"{NS}NextMarker") or max(folders + files)
        if nxt <= after:
            raise RuntimeError("the file list repeated itself")
        after = nxt


def read(raw):
    """Rows of (day, open, close, dollars traded) from one monthly file."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    out = []
    for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))):
        if not r or not r[0].isdigit():
            continue
        t = int(r[0])
        t = t // 1000 if t > 10 ** 14 else t             # newer files count in microseconds
        if t % 86_400_000:
            raise ValueError("a daily candle doesn't start at midnight UTC")
        out.append((t // 86_400_000, float(r[1]), float(r[4]), float(r[7])))
    return out


def one_coin(folder, last, fetch=get):
    symbol = folder.rstrip("/").split("/")[-1]
    keys = [k for k in listing(f"{folder}1d/", fetch)[1] if k.endswith(".zip")]
    keys = [k for k in keys if k[-11:-4] <= last]
    rows = [r for k in sorted(keys) for r in read(fetch(FILES + urllib.parse.quote(k)))]
    return symbol[:-4], rows


def table(coins):
    """{coin: rows} as arrays of days by coins. A day without trading counts as missing."""
    names = sorted(c for c in coins if coins[c])
    first = min(r[0] for c in names for r in coins[c])
    n = max(r[0] for c in names for r in coins[c]) - first + 1
    o, c, v = (np.full((n, len(names)), np.nan) for _ in range(3))
    for j, name in enumerate(names):
        for d, a, b, q in coins[name]:
            if a > 0 and b > 0 and q > 0:
                o[d - first, j], c[d - first, j], v[d - first, j] = a, b, q
    return dict(names=np.array(names), day=np.arange(first, first + n), o=o, c=c, v=v)


def load(cache, fetch=get):
    f = cache / f"coins15-{PLAN['last_month']}.npz"
    if not f.exists():
        folders = [x for x in listing(ROOT, fetch)[0] if x.endswith("USDT/")]
        print(len(folders), "coins against USDT", flush=True)
        with ThreadPoolExecutor(12) as pool:
            coins = dict(pool.map(lambda x: one_coin(x, PLAN["last_month"], fetch), folders))
        cache.mkdir(exist_ok=True)
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **table(coins))
        tmp.rename(f)
    with np.load(f) as z:
        return {k: z[k] for k in z.files}


def coinbase(coin, first, last, fetch=get):
    """{day: closing price in dollars}, to compare with."""
    out, at = {}, day(first)
    while at <= day(last):
        a, b = (np.datetime64(x, "D") for x in (at, min(at + 290, day(last))))
        for r in json.loads(fetch(COINBASE.format(coin, a, b))):
            out[r[0] // 86400] = float(r[4])
        at += 291
        time.sleep(0.3)
    return out
