"""Build dashboard.html from your private files in trader/ and open it in the browser.

Reads trader/companies.json (from import_xlsx.py), refreshes trader/levels.json (levels.py) unless
--no-refresh, fetches news with the trader-news skill and shows trader/suggestions.json if present.
Usage: python scripts/dashboard.py [--no-open] [--no-refresh] [--no-news]
"""
import argparse
import html
import json
import os
import subprocess
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.join(".claude", "skills")
OUT = "dashboard.html"
NEWS_CACHE = "trader/news.json"
LEVELS = ("aceptable", "muy_bueno", "excelente")


def load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def run_json(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding="utf-8")
    try:
        return json.loads(p.stdout)
    except ValueError:
        sys.stderr.write(p.stdout + p.stderr)
        return {}


def esc(x):
    return html.escape("" if x is None else str(x))


def money(x):
    if x is None:
        return "-"
    return "{:,.2f}".format(x) if x >= 1 else "{:,.3f}".format(x)


def signed(x, suffix="", money_fmt=False):
    if x is None:
        return "<td data-v=''>-</td>"
    cls = "up" if x > 0 else "down" if x < 0 else ""
    txt = ("{:+,.2f}" if money_fmt and abs(x) >= 1 or not money_fmt else "{:+,.3f}").format(x)
    return "<td class='num %s' data-v='%s'>%s%s</td>" % (cls, x, txt, suffix)


def alert_status(price, alerts):
    if not alerts:
        return "none", "—", "Sin alerta"
    pending = [a for a in alerts if a < price]
    hit = [a for a in alerts if a >= price]
    if pending and not hit:
        return "on", "✅", "Alerta activa"
    if pending:
        return "part", "✅", "Activa (%d ya alcanzada%s)" % (len(hit), "s" if len(hit) > 1 else "")
    return "hit", "🔔", "Todas alcanzadas: el precio ya está por debajo"


SETUP_ES = {"breakout_20d": "Rompe máximo de 20 días", "bull_flag": "Bandera alcista",
            "reclaim_ma20": "Recupera media de 20 días", "oversold": "Sobrevendida (RSI < 30)",
            "oversold_bounce": "Rebote desde sobreventa"}
ICON_EDIT = ("<svg viewBox='0 0 24 24' width='15' height='15' fill='none' stroke='currentColor' stroke-width='2' "
             "stroke-linecap='round' stroke-linejoin='round'><path d='M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9'/>"
             "<path d='M10.3 21a1.94 1.94 0 0 0 3.4 0'/></svg>")


def company_rows(companies, levels):
    rows = []
    for c in companies:
        sym = c.get("yahoo")
        lv = levels.get(sym)
        if not lv:
            continue
        p = lv["price"]
        sug = lv["suggested"]
        cells = []
        for k in LEVELS:
            v = sug[k]
            mine = c.get("my_levels", {}).get(k)
            tip = "Tu alerta en este nivel: %s" % money(mine) if mine else "Sin alerta tuya en este nivel"
            cells.append("<td class='num lvl %s' data-v='%s' title='%s'>%s%s</td>" % (
                "reached" if p <= v else "", v, esc(tip), money(v),
                "<div class='sub'>tuya %s</div>" % money(mine) if mine else ""))
        alerts = c.get("alerts", [])
        state, icon, tip = alert_status(p, alerts)
        chips = "".join("<span class='chip %s'>%s</span>" % ("hit" if a >= p else "", money(a)) for a in alerts) \
            or "<span class='sub'>Sin alertas</span>"
        warn = "" if lv["reliable"] else (" <span class='warn' title='Solo %d días de historial: niveles poco fiables'>"
                                          "⚠</span>" % lv["days"])
        rows.append(
            "<tr data-alert='%s' data-sym='%s' data-name='%s' data-price='%s' data-alerts='%s' data-sug='%s' data-my='%s'>"
            "<td><div class='co link' onclick='openInfo(this.closest(\"tr\").dataset.sym)' "
            "title='Ver historial y situación'>%s%s</div><div class='sub'>%s</div></td>"
            "<td class='num' data-v='%s'><b>%s</b></td>%s%s%s"
            "<td class='num' data-v='%s'>%.1f%%</td><td data-v='%s'>%s</td>%s"
            "<td data-v='%s'><div class='alerts'>%s<button class='btn-ic live-only' onclick='openDlg(this)' "
            "title='Gestionar alertas'>%s</button></div></td>"
            "<td class='center' data-v='%s' title='%s'>%s</td></tr>" % (
                state, esc(sym), esc(c["name"]), p, esc(json.dumps(alerts)), esc(json.dumps(sug)), esc(json.dumps(c.get("my_levels", {}))),
                esc(c["name"]), warn, esc(sym), p, money(p),
                signed(lv["change"], money_fmt=True), signed(lv["change_pct"], "%"), signed(lv["month_pct"], "%"),
                lv["from_high_pct"], lv["from_high_pct"], esc(sort_date(c.get("earnings"))),
                esc(c.get("earnings") or "-"), "".join(cells),
                max(alerts or [0]), chips, ICON_EDIT, state, esc(tip), icon))
    return "".join(rows)


def news_block(items):
    if not items:
        return "<div class='empty'>Sin noticias en las últimas 48 h.</div>"
    out = []
    for i in items:
        out.append(
            "<a class='news' data-t='%s' href='%s' target='_blank' rel='noopener'>"
            "<span class='tk'>%s</span><span class='nt'>%s</span>"
            "<span class='meta'>%s · <time data-iso='%s'></time></span></a>" % (
                esc(i.get("ticker")), esc(i.get("link")), esc(i.get("ticker")), esc(i.get("title")),
                esc(i.get("source")), esc(i.get("time"))))
    return "".join(out)


def news_filters(items):
    seen = []
    for i in items:
        t = i.get("ticker")
        if t and t not in seen:
            seen.append(t)
    return "".join("<button class='pill' data-t='%s' onclick='newsFilter(this)'>%s</button>" % (esc(t), esc(t))
                   for t in seen[:14])


def sugg_block(hits, known):
    hits = [h for h in hits if h.get("symbol") not in known]
    if not hits:
        return ("<div class='empty'><div class='big'>💡</div><b>Todavía no hay sugerencias</b>"
                "<p>Cada día laborable, antes de la apertura, se revisan unas 5.900 acciones de EE. UU. y te llegan por "
                "Telegram las 6 más relevantes.</p><p class='sub'>Para verlas aquí: "
                "<code>python .claude/skills/trader-scanner/scan.py daily --out trader/suggestions.json</code></p></div>")
    out = []
    for h in hits:
        tags = "".join("<span class='tag'>%s<i class='ih' data-h='%s' tabindex='0'>i</i></span>" % (
            esc(SETUP_ES.get(k, k)), esc(SETUP_ES.get(k, k))) for k in h.get("setups", []))
        out.append("<div class='sg' onclick='openInfo(\"%s\")' title='Ver historial y situación'>" % esc(h["symbol"]) +
                   "<div><div class='co'>%s</div><div class='sub'>%s</div></div>"
                   "<div class='tags'>%s</div><div class='num'><b>%s</b><div class='sub'>RSI %s<i class='ih' data-h='RSI 14' tabindex='0'>i</i></div></div>"
                   "<button class='btn small live-only' onclick='event.stopPropagation();openNew(\"%s\")'>+ Añadir</button></div>" % (
                       esc(h["symbol"]), esc(h.get("name") or ""), tags, money(h.get("price")),
                       esc(h.get("rsi", "-")), esc(h["symbol"])))
    return "".join(out)


def sort_date(d):
    if not d or d.count(".") != 2:
        return "9999"
    day, month, year = d.split(".")
    return year + month + day


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--no-refresh", action="store_true", help="reuse trader/levels.json")
    ap.add_argument("--no-news", action="store_true", help="reuse the last news (trader/news.json)")
    a = ap.parse_args()

    companies = load("trader/companies.json", {}).get("companies", [])
    if not companies:
        sys.exit("No companies: run python scripts/import_xlsx.py your-file.xlsx first.")
    if not a.no_refresh or not os.path.exists("trader/levels.json"):
        subprocess.run([sys.executable, os.path.join(HERE, "levels.py")], check=False)
    lv = load("trader/levels.json", {})
    levels = lv.get("levels", {})

    news = load(NEWS_CACHE, {}) if a.no_news else {}
    if not a.no_news:
        tickers = [c["yahoo"] for c in companies if c.get("yahoo") and not c["yahoo"].startswith("^")]
        news = run_json([os.path.join(SKILLS, "trader-news", "news.py"), "--tickers"] + tickers +
                        ["--hours", "48", "--all", "--dry-run", "--no-moves", "--json"])
        if news:
            with open(NEWS_CACHE, "w", encoding="utf-8") as fh:
                json.dump(news, fh)
    items = sorted(news.get("items", []), key=lambda i: i.get("time") or "", reverse=True)[:60]
    known = {c.get("yahoo") for c in companies}
    import rank_suggestions
    sugg = rank_suggestions.top(load("trader/suggestions.json", {}).get("hits", []), known)

    counts = {k: 0 for k in ("on", "part", "hit", "none")}
    for c in companies:
        if c.get("yahoo") in levels:
            counts[alert_status(levels[c["yahoo"]]["price"], c.get("alerts", []))[0]] += 1

    page = TEMPLATE
    for k, v in {"updated": esc(lv.get("updated", "")), "rows": company_rows(companies, levels),
                 "on": str(counts["on"] + counts["part"]), "hit": str(counts["hit"]), "none": str(counts["none"]),
                 "news": news_block(items), "nfilters": news_filters(items), "ncount": str(len(items)),
                 "sugg": sugg_block(sugg, known)}.items():
        page = page.replace("{{%s}}" % k, v)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("wrote " + OUT)
    if not a.no_open:
        webbrowser.open("file://" + os.path.abspath(OUT))


TEMPLATE = open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()


if __name__ == "__main__":
    main()
