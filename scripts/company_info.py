"""History and current situation of one company, for the info dialog.

info(sym) fetches 5 years of weekly and 1 year of daily closes from Yahoo and returns returns,
drawdowns, volatility, trend, RSI and a checklist of signals for and against buying the dip now.
Not advice: a summary of the price history.

Usage: python scripts/company_info.py TICKER   (prints JSON)
"""
import http.cookiejar
import json
import math
import sys
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (compatible; stock-dashboard)"}


def chart(sym, rng, interval):
    url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=%s" % (
        urllib.parse.quote(sym), rng, interval)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    pts = [(t, c) for t, c in zip(res.get("timestamp", []), res["indicators"]["quote"][0]["close"]) if c is not None]
    return res["meta"], pts


BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/131.0 Safari/537.36"}
_SESSION = {"opener": None, "crumb": None}


def _yahoo_session(reset=False):
    """Yahoo's quoteSummary needs a cookie and a 'crumb' token; no account or personal data."""
    if _SESSION["crumb"] and not reset:
        return _SESSION["opener"], _SESSION["crumb"]
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = list(BROWSER_UA.items())
    try:
        op.open("https://fc.yahoo.com", timeout=10).read()
    except Exception:
        pass  # answers 404 but still sets the cookie
    crumb = op.open("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=10).read().decode().strip()
    _SESSION.update(opener=op, crumb=crumb)
    return op, crumb


def valuation(sym):
    """PER, forward PER, PEG, price/book, margins, growth, debt and analyst target. {} when not available."""
    for attempt in (0, 1):
        try:
            op, crumb = _yahoo_session(reset=attempt == 1)
            url = ("https://query2.finance.yahoo.com/v10/finance/quoteSummary/%s?modules=summaryDetail,"
                   "defaultKeyStatistics,financialData&crumb=%s" % (urllib.parse.quote(sym), urllib.parse.quote(crumb)))
            d = json.load(op.open(url, timeout=15))["quoteSummary"]["result"][0]
            break
        except Exception:
            d = None
    if not d:
        return {}
    sd, ks, fd = d.get("summaryDetail", {}), d.get("defaultKeyStatistics", {}), d.get("financialData", {})
    g = lambda o, k: (o.get(k) or {}).get("raw") if isinstance(o.get(k), dict) else None  # noqa: E731
    v = {"pe": g(sd, "trailingPE"), "forward_pe": g(sd, "forwardPE") or g(ks, "forwardPE"), "peg": g(ks, "pegRatio"),
         "pb": g(ks, "priceToBook"), "margin": g(fd, "profitMargins"), "revenue_growth": g(fd, "revenueGrowth"),
         "earnings_growth": g(fd, "earningsGrowth"), "debt_equity": g(fd, "debtToEquity"),
         "target": g(fd, "targetMeanPrice"), "analysts": g(fd, "numberOfAnalystOpinions"),
         "recommendation": fd.get("recommendationKey"), "eps": g(ks, "trailingEps")}
    return {k: x for k, x in v.items() if x is not None}


def search(q, n=8):
    url = "https://query2.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode(
        {"q": q, "quotesCount": n, "newsCount": 0})
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10) as r:
        quotes = json.load(r).get("quotes", [])
    out = []
    for x in quotes:
        if x.get("quoteType") not in ("EQUITY", "ETF", "CRYPTOCURRENCY", "INDEX") or not x.get("symbol"):
            continue
        out.append({"symbol": x["symbol"], "name": x.get("longname") or x.get("shortname") or x["symbol"],
                    "exchange": x.get("exchDisp") or x.get("exchange") or "", "type": x.get("typeDisp") or ""})
    return out


def ret(closes, n):
    return (closes[-1] / closes[-1 - n] - 1) * 100 if len(closes) > n else None


def max_drawdown(closes):
    peak, worst = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        worst = min(worst, c / peak - 1)
    return worst * 100


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[-n - 1:-1], closes[-n:]):
        gains += max(b - a, 0)
        losses += max(a - b, 0)
    return 100.0 if losses == 0 else 100 - 100 / (1 + gains / losses)


def sma(closes, n):
    part = closes[-n:]
    return sum(part) / len(part) if part else None


def thin(pts, n=180):
    step = max(1, len(pts) // n)
    out = pts[::step]
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return [[t, round(c, 4)] for t, c in out]


def charts(sym, d, w):
    """Price series per range: 7 días and 1 mes hourly, 6 meses and 1 año daily, 5 años weekly, total monthly."""
    out = {"3m": thin(d[-63:], 260), "6m": thin(d[-126:], 260), "1y": thin(d, 260),
           "3y": thin(w[-156:], 260), "5y": thin(w, 260)}
    try:
        _, h = chart(sym, "1mo", "60m")
        if h:
            out["1m"] = thin(h, 260)
            out["7d"] = thin([p for p in h if p[0] >= h[-1][0] - 7 * 86400], 260)
    except Exception:
        pass
    try:
        _, m = chart(sym, "max", "1mo")
        if m:
            out["max"] = thin(m, 260)
    except Exception:
        pass
    return out


def info(sym):
    meta, d = chart(sym, "1y", "1d")
    _, w = chart(sym, "5y", "1wk")
    dc, wc = [c for _, c in d], [c for _, c in w]
    price = meta.get("regularMarketPrice") or dc[-1]
    same = abs(dc[-1] - price) <= abs(price) * 1e-4
    prev = (dc[-2] if len(dc) > 1 else None) if same else dc[-1]
    daily = [math.log(b / a) for a, b in zip(dc[:-1], dc[1:]) if a > 0 and b > 0]
    mean = sum(daily) / len(daily) if daily else 0
    vol = math.sqrt(sum((x - mean) ** 2 for x in daily) / max(len(daily) - 1, 1)) * math.sqrt(252) * 100
    years = len(wc) / 52.0
    cagr = ((wc[-1] / wc[0]) ** (1 / years) - 1) * 100 if years >= 1 and wc[0] > 0 else None
    i = {
        "symbol": sym, "name": meta.get("longName") or meta.get("shortName") or sym,
        "currency": meta.get("currency"), "price": price, "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "prev_close": prev,
        "returns": {"1 mes": ret(dc, 21), "3 meses": ret(dc, 63), "6 meses": ret(dc, 126), "1 año": ret(dc, 251),
                    "3 años": ret(wc, 156), "5 años": ret(wc, 259)},
        "cagr_5y": cagr, "years": round(years, 1),
        "high_52w": max(dc), "low_52w": min(dc), "from_high_52w": (price / max(dc) - 1) * 100,
        "high_5y": max(wc), "from_high_5y": (price / max(wc) - 1) * 100,
        "max_drawdown_5y": max_drawdown(wc), "volatility": vol,
        "sma50": sma(dc, 50), "sma200": sma(dc, 200), "rsi": rsi(dc),
        "chart_1y": thin(d, 260), "chart_5y": thin(w, 260),
    }
    i["charts"] = charts(sym, d, w)
    i["valuation"] = valuation(sym)
    i["signals"] = signals(i)
    good = sum(1 for k, _ in i["signals"] if k == "good")
    bad = sum(1 for k, _ in i["signals"] if k == "bad")
    i["verdict"] = ("good" if good - bad >= 2 else "bad" if bad - good >= 2 else "mixed", good, bad)
    return i


def signals(i):
    """[(kind, text)] kind: good / bad / info."""
    s = []
    fh = i["from_high_52w"]
    if fh <= -25:
        s.append(("good", "Cotiza un %.0f%% por debajo de su máximo anual: descuento grande." % -fh))
    elif fh <= -10:
        s.append(("good", "Cotiza un %.0f%% por debajo de su máximo anual." % -fh))
    else:
        s.append(("bad", "Está cerca de su máximo anual (%.0f%%): poco descuento." % fh))
    if i["cagr_5y"] is None:
        s.append(("info", "Menos de 1 año de historial: no hay datos para juzgar su trayectoria."))
    elif i["cagr_5y"] >= 8:
        s.append(("good", "Históricamente sube: %+.1f%% al año de media en %.0f años." % (i["cagr_5y"], i["years"])))
    elif i["cagr_5y"] >= 0:
        s.append(("info", "Crecimiento histórico flojo: %+.1f%% al año en %.0f años." % (i["cagr_5y"], i["years"])))
    else:
        s.append(("bad", "Históricamente baja: %+.1f%% al año en %.0f años." % (i["cagr_5y"], i["years"])))
    if i["sma200"] and len(i["chart_1y"]) > 150:
        if i["price"] >= i["sma200"]:
            s.append(("good", "Por encima de la media de 200 días: la tendencia de fondo sigue al alza."))
        else:
            s.append(("bad", "Por debajo de la media de 200 días: tendencia de fondo bajista, puede seguir cayendo."))
    if i["rsi"] is not None:
        if i["rsi"] < 30:
            s.append(("good", "RSI %.0f: sobrevendida, las caídas suelen frenarse en esta zona." % i["rsi"]))
        elif i["rsi"] > 70:
            s.append(("bad", "RSI %.0f: sobrecomprada, suele corregir." % i["rsi"]))
        else:
            s.append(("info", "RSI %.0f: zona neutral." % i["rsi"]))
    if i["volatility"] >= 60:
        s.append(("bad", "Muy volátil (%.0f%% anual): movimientos bruscos en los dos sentidos." % i["volatility"]))
    elif i["volatility"] <= 25:
        s.append(("good", "Poco volátil (%.0f%% anual): comportamiento estable." % i["volatility"]))
    if i["max_drawdown_5y"] <= -60:
        s.append(("bad", "En estos años llegó a caer un %.0f%% desde máximos." % -i["max_drawdown_5y"]))
    s.extend(valuation_signals(i))
    m = i["returns"].get("1 mes")
    if m is not None and m <= -15:
        s.append(("info", "Ha caído un %.0f%% en el último mes: revisa las noticias antes de decidir." % -m))
    return s


def valuation_signals(i):
    v, s = i.get("valuation") or {}, []
    if not v:
        return s
    pe, fpe = v.get("pe"), v.get("forward_pe")
    if pe is None and v.get("eps") is not None and v["eps"] <= 0:
        s.append(("bad", "Pierde dinero (beneficio por acción negativo): el PER no se puede calcular."))
    elif pe is not None:
        if pe <= 15:
            s.append(("good", "PER %.1f: barata respecto a lo que gana (15 o menos)." % pe))
        elif pe <= 25:
            s.append(("info", "PER %.1f: valoración razonable (15–25)." % pe))
        elif pe <= 40:
            s.append(("bad", "PER %.1f: valoración exigente (25–40), el mercado espera mucho crecimiento." % pe))
        else:
            s.append(("bad", "PER %.1f: muy cara respecto a lo que gana hoy (más de 40)." % pe))
    if pe and fpe and fpe < pe * 0.85:
        s.append(("good", "PER futuro %.1f por debajo del actual: los analistas esperan que el beneficio crezca." % fpe))
    elif pe and fpe and fpe > pe * 1.1:
        s.append(("bad", "PER futuro %.1f por encima del actual: se espera que el beneficio baje." % fpe))
    peg = v.get("peg")
    if peg is not None and peg > 0:
        if peg < 1:
            s.append(("good", "PEG %.2f: el precio es bajo para lo que crece (menos de 1)." % peg))
        elif peg > 2:
            s.append(("bad", "PEG %.2f: el precio es alto para lo que crece (más de 2)." % peg))
    rg = v.get("revenue_growth")
    if rg is not None:
        if rg >= 0.10:
            s.append(("good", "Ingresos creciendo un %.0f%% al año." % (rg * 100)))
        elif rg < 0:
            s.append(("bad", "Ingresos cayendo un %.0f%% al año." % (-rg * 100)))
    if v.get("margin") is not None and v["margin"] < 0:
        s.append(("bad", "Margen de beneficio negativo (%.0f%%)." % (v["margin"] * 100)))
    if v.get("debt_equity") is not None and v["debt_equity"] > 200:
        s.append(("bad", "Mucha deuda: %.0f%% de su patrimonio." % v["debt_equity"]))
    t = v.get("target")
    if t and i.get("price"):
        up = (t / i["price"] - 1) * 100
        s.append(("info", "Precio objetivo medio de %s analistas: %.2f (%+.0f%% desde el actual)." % (
            int(v.get("analysts") or 0) or "los", t, up)))
    return s


if __name__ == "__main__":
    print(json.dumps(info(sys.argv[1].upper()), indent=1, ensure_ascii=False)[:1500])
