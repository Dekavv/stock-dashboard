"""Keep only the most relevant scanner hits (trader/suggestions.json) for a buy-the-dip investor.

Score: oversold setups first, then a reclaimed 20-day average, then breakouts; more setups add points.
Only liquid names (dollar volume >= MIN_DOLLAR_VOL) that are not already on your list.
Ties go to the bigger dollar volume (a proxy for company size).

Usage: python scripts/rank_suggestions.py [--top 6] [--text]   (--text prints a Telegram-ready list)
"""
import argparse
import json

MIN_DOLLAR_VOL = 50_000_000
WEIGHT = {"oversold_bounce": 5, "oversold": 4, "reclaim_ma20": 3, "bull_flag": 2, "breakout_20d": 1}
SETUP_ES = {"breakout_20d": "Rompe máximo de 20 días", "bull_flag": "Bandera alcista",
            "reclaim_ma20": "Recupera media de 20 días", "oversold": "Sobrevendida (RSI < 30)",
            "oversold_bounce": "Rebote desde sobreventa"}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def names():
    try:
        with open("trader/universe.txt", encoding="utf-8") as fh:
            return dict(l.rstrip("\n").split("|", 1) for l in fh if "|" in l)
    except OSError:
        return {}


def top(hits, known=(), n=6):
    nm = names()
    out = []
    for h in hits:
        sym = h.get("symbol")
        dv = (h.get("price") or 0) * (h.get("volume") or 0)
        if not sym or sym in known or dv < MIN_DOLLAR_VOL:
            continue
        setups = h.get("setups", [])
        score = max((WEIGHT.get(s, 0) for s in setups), default=0) + len(setups) - 1
        out.append(dict(h, name=h.get("name") or nm.get(sym, ""), score=score, dollar_volume=dv))
    out.sort(key=lambda h: (-h["score"], -h["dollar_volume"]))
    return out[:n]


def known_symbols():
    comp = load("trader/companies.json", {}).get("companies", [])
    wl = load("trader/watchlist.json", {}).get("hits", [])
    return {c.get("yahoo") for c in comp} | {h.get("symbol") for h in wl}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--text", action="store_true")
    a = ap.parse_args()
    best = top(load("trader/suggestions.json", {}).get("hits", []), known_symbols(), a.top)
    if a.text:
        if not best:
            print("Hoy no hay sugerencias relevantes.")
        for h in best:
            print("• %s (%s) $%.2f: %s" % (h["symbol"], h["name"][:40], h["price"],
                                         ", ".join(SETUP_ES.get(s, s) for s in h.get("setups", []))))
    else:
        print(json.dumps(best, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
