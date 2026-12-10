"""Import a broker/Investing.com watchlist export into trader/companies.json (private, gitignored).

Expected workbook:
  sheet 1: a header row with Nombre, Símbolo, Mercado, ..., Fecha próx. resultados
  sheet 2: Nombre, Tipo, Condición de la alerta ("Desciende de 75,00"); a blank name continues the
           company above.

Alert prices map to levels: 1 alert = excelente; 2 = muy bueno + excelente;
3 or more = aceptable + muy bueno + excelente (highest to lowest; extra ones are kept as "extra").

Usage: python scripts/import_xlsx.py path/to/file.xlsx
Needs: pip install openpyxl
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request


OUT = "trader/companies.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; stock-dashboard)"}
SPECIAL = {"BTC/USD": "BTC-USD", "BRKB": "BRK-B", "US500": "^GSPC"}
SUFFIX = {"TSXV": ".V", "TSX": ".TO"}


def norm(name):
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def num(text):
    m = re.search(r"([\d.]+(?:,\d+)?)", str(text))
    return float(m.group(1).replace(".", "").replace(",", ".")) if m else None


def yahoo_symbol(sym, market):
    s = str(sym).strip()
    if s.upper() in SPECIAL:
        return SPECIAL[s.upper()]
    return s.upper().replace(".", "-") + SUFFIX.get(str(market or "").strip().upper(), "")


def search(name):
    url = "https://query2.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode(
        {"q": name, "quotesCount": 3, "newsCount": 0})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            quotes = json.load(r).get("quotes", [])
    except Exception:
        return None
    eq = [q for q in quotes if q.get("quoteType") == "EQUITY"] or quotes
    return eq[0]["symbol"] if eq else None


def header_index(row, *names):
    keys = [norm(c) for c in row]
    for n in names:
        if norm(n) in keys:
            return keys.index(norm(n))
    return None


def set_alerts(c, prices):
    """Store alert prices (high to low, no duplicates) and map them to the three levels."""
    a = sorted({round(float(p), 4) for p in prices}, reverse=True)
    names = {1: ["excelente"], 2: ["muy_bueno", "excelente"]}.get(len(a), ["aceptable", "muy_bueno", "excelente"])
    lv = {}
    if a:
        top = a[:-3] if len(a) > 3 else []
        rest = a[len(top):]
        for k, p in zip(names[-len(rest):], rest):
            lv[k] = p
        if top:
            lv["extra"] = top
    c["alerts"] = a
    c["my_levels"] = lv
    return c


def main(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    s1, s2 = wb.worksheets[0], wb.worksheets[1]

    companies, by_name = [], {}
    rows = list(s1.iter_rows(values_only=True))
    head = next(i for i, r in enumerate(rows) if header_index(r, "Nombre") is not None)
    h = rows[head]
    ci = {k: header_index(h, *v) for k, v in {
        "name": ("Nombre",), "symbol": ("Símbolo", "Simbolo", "Symbol"), "market": ("Mercado", "Exchange"),
        "earnings": ("Fecha próx. resultados", "Fecha prox. resultados")}.items()}
    for r in rows[head + 1:]:
        name = r[ci["name"]] if ci["name"] is not None else None
        sym = r[ci["symbol"]] if ci["symbol"] is not None else None
        if not name or not sym:
            continue
        c = {"name": str(name).strip(), "symbol": str(sym).strip(),
             "yahoo": yahoo_symbol(sym, r[ci["market"]] if ci["market"] is not None else ""),
             "earnings": (str(r[ci["earnings"]]).strip() if ci["earnings"] is not None and r[ci["earnings"]]
                          not in (None, "--") else None),
             "alerts": [], "in_watchlist": True}
        companies.append(c)
        by_name[norm(name)] = c

    current = None
    rows2 = list(s2.iter_rows(values_only=True))
    ni = header_index(rows2[0], "Nombre")
    ti = header_index(rows2[0], "Condición de la alerta", "Condicion de la alerta")
    for r in rows2[1:]:
        name, cond = r[ni], r[ti]
        if name:
            key = norm(name)
            current = by_name.get(key)
            if current is None:
                ysym = search(str(name).strip())
                print("not in sheet 1: %-24s -> Yahoo search: %s" % (str(name).strip(), ysym))
                current = {"name": str(name).strip(), "symbol": ysym, "yahoo": ysym, "earnings": None,
                           "alerts": [], "in_watchlist": False}
                companies.append(current)
                by_name[key] = current
        price = num(cond)
        if current is not None and price is not None and "desciende" in str(cond).lower():
            if price not in current["alerts"]:
                current["alerts"].append(price)

    for c in companies:
        set_alerts(c, c["alerts"])

    os.makedirs("trader", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"companies": companies}, fh, indent=2, ensure_ascii=False)
    n = sum(1 for c in companies if c["alerts"])
    print("wrote %s: %d companies, %d with alerts, %d alert prices" % (
        OUT, len(companies), n, sum(len(c["alerts"]) for c in companies)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
