"""Fetch one year of daily closes per company and suggest three buy levels.

Method (technical, from the stock's own last 12 months; not advice):
  aceptable  = 35th percentile of the daily closes  (price was this low or lower ~35% of days)
  muy bueno  = 15th percentile
  excelente  = 3rd percentile                        (close to the 52-week low)
Each level is also capped at 95% of the 200-day average when that is lower for "muy bueno",
so a stock that only went up does not get a "muy bueno" level right under today's price.

Reads trader/companies.json, writes trader/levels.json.
Usage: python scripts/levels.py
"""
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request

IN, OUT = "trader/companies.json", "trader/levels.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; stock-dashboard)"}
HOSTS = ("query2", "query1")
MIN_DAYS = 120  # fewer days than this: levels are flagged as unreliable


def chart(sym):
    q = urllib.parse.quote(sym)
    for host in HOSTS:
        url = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d" % (host, q)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                res = json.load(r)["chart"]["result"][0]
            return res
        except Exception as e:
            err = e
            time.sleep(1)
    raise RuntimeError("%s: %s" % (sym, err))


def pct(values, p):
    v = sorted(values)
    k = (len(v) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def nice(x):
    """Round to a price people would type: 2 significant decimals for small prices."""
    if x >= 100:
        return round(x)
    if x >= 10:
        return round(x * 2) / 2
    if x >= 1:
        return round(x, 2)
    return round(x, 3)


def ordered(s):
    """Keep aceptable >= muy bueno >= excelente after rounding."""
    s["muy_bueno"] = min(s["muy_bueno"], s["aceptable"])
    s["excelente"] = min(s["excelente"], s["muy_bueno"])
    return s


def analyse(res):
    meta = res["meta"]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
    price = meta.get("regularMarketPrice") or closes[-1]
    # the last daily bar is today's session when it matches the live price
    same = abs(closes[-1] - price) <= abs(price) * 1e-4
    prev = (closes[-2] if len(closes) > 1 else None) if same else closes[-1]
    sma200 = sum(closes[-200:]) / len(closes[-200:])
    month = closes[-22] if len(closes) > 22 else closes[0]
    lv = {"aceptable": pct(closes, 35), "muy_bueno": min(pct(closes, 15), sma200 * 0.95),
          "excelente": pct(closes, 3)}
    lv["muy_bueno"] = max(lv["muy_bueno"], lv["excelente"])
    return {
        "price": price, "prev_close": prev,
        "change": price - prev if prev else None,
        "change_pct": (price / prev - 1) * 100 if prev else None,
        "month_pct": (price / month - 1) * 100,
        "high_52w": max(closes), "low_52w": min(closes), "sma200": sma200,
        "from_high_pct": (price / max(closes) - 1) * 100,
        "days": len(closes), "reliable": len(closes) >= MIN_DAYS,
        "currency": meta.get("currency"),
        "suggested": ordered({k: nice(v) for k, v in lv.items()}),
    }


def main():
    companies = json.load(open(IN, encoding="utf-8"))["companies"]
    out, errors = {}, []
    for c in companies:
        sym = c.get("yahoo")
        if not sym:
            continue
        try:
            out[sym] = analyse(chart(sym))
        except Exception as e:
            errors.append(str(e))
        time.sleep(0.4)
    doc = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "levels": out,
           "errors": errors}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    print("wrote %s: %d companies, %d errors" % (OUT, len(out), len(errors)))
    for e in errors:
        print("error: " + e)


if __name__ == "__main__":
    sys.exit(main())
