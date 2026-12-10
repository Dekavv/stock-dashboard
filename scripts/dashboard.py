"""Build dashboard.html from your private files in trader/ and open it in the browser.

Reads trader/watchlist.json (companies), trader/alerts.json (price alerts) and
trader/suggestions.json (scanner hits, if any). Fetches fresh quotes and news with the skills.
Usage: python scripts/dashboard.py [--no-open]
"""
import argparse
import html
import json
import os
import subprocess
import sys
import webbrowser

SKILLS = os.path.join(".claude", "skills")
OUT = "dashboard.html"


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    watch = load("trader/watchlist.json", {}).get("hits", [])
    rules = load("trader/alerts.json", {}).get("rules", [])
    sugg = load("trader/suggestions.json", {}).get("hits", [])
    tickers = sorted({h["symbol"].upper() for h in watch if h.get("symbol")} |
                     {r["symbol"].upper() for r in rules if r.get("symbol")})
    if not tickers:
        sys.exit("No companies: copy examples/watchlist.example.json to trader/watchlist.json and edit it.")

    news = run_json([os.path.join(SKILLS, "trader-news", "news.py"), "--tickers"] + tickers +
                    ["--hours", "72", "--all", "--dry-run", "--json"])
    moves = {m["ticker"]: m for m in news.get("moves", [])}
    names = {h["symbol"].upper(): h.get("name") for h in watch if h.get("symbol")}

    rows = []
    for t in tickers:
        m = moves.get(t, {})
        pct = m.get("pct")
        cls = "up" if (pct or 0) > 0 else "down" if (pct or 0) < 0 else ""
        my = [r for r in rules if str(r.get("symbol", "")).upper() == t]
        al = ", ".join("%s %s" % (r["type"], r.get("price", str(r.get("pct", "")) + "%")) for r in my)
        rows.append("<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td class='%s'>%s</td><td>%s</td></tr>" % (
            esc(t), esc(names.get(t) or ""), esc(m.get("price", "-")), cls,
            "-" if pct is None else "%+.2f%%" % pct, esc(al)))

    items = sorted(news.get("items", []), key=lambda i: i.get("time") or "", reverse=True)[:40]
    news_html = "".join(
        "<li><span class='tag'>%s</span> <a href='%s' target='_blank' rel='noopener'>%s</a> "
        "<small>%s · %s</small></li>" % (esc(i.get("ticker")), esc(i.get("link")), esc(i.get("title")),
                                         esc(i.get("source")), esc((i.get("time") or "")[:16].replace("T", " ")))
        for i in items) or "<li>No news in the last 72 h.</li>"

    sugg_html = "".join(
        "<li><b>%s</b> %s <small>%s</small></li>" % (
            esc(h.get("symbol")), esc(h.get("name") or ""), esc(", ".join(h.get("setups", []))))
        for h in sugg[:20]) or ("<li>No suggestions yet. Run: <code>python .claude/skills/trader-scanner/scan.py "
                                "daily --out trader/suggestions.json</code></li>")

    page = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Stock dashboard</title>
<style>
body{font:15px/1.45 system-ui,sans-serif;margin:0;padding:24px;background:#f6f7f9;color:#1d2330}
@media (prefers-color-scheme:dark){body{background:#14171c;color:#e4e7ec}.card{background:#1d2129!important}a{color:#8ab4ff}}
h1{margin:0 0 16px;font-size:22px} h2{font-size:16px;margin:0 0 10px}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(380px,1fr))}
.card{background:#fff;border-radius:10px;padding:16px;box-shadow:0 1px 3px #0002}
table{width:100%%;border-collapse:collapse} td,th{padding:6px 8px;text-align:left;border-bottom:1px solid #8883}
.up{color:#1a8f4c}.down{color:#d0353f} ul{padding-left:18px;margin:0} li{margin:6px 0}
.tag{font-size:12px;padding:1px 6px;border-radius:4px;background:#8882} small{opacity:.65}
</style></head><body>
<h1>Stock dashboard <small>%s</small></h1>
<div class="grid">
<div class="card"><h2>Seguimiento</h2><table><tr><th>Ticker</th><th>Nombre</th><th>Precio</th><th>Día</th><th>Alertas</th></tr>%s</table></div>
<div class="card"><h2>Sugerencias (patrones de gráfico, no es consejo)</h2><ul>%s</ul></div>
<div class="card" style="grid-column:1/-1"><h2>Noticias</h2><ul>%s</ul></div>
</div><p><small>Datos gratuitos de Yahoo y SEC, con retraso. No es asesoramiento financiero.</small></p>
</body></html>""" % (esc(news.get("checked", "")[:16].replace("T", " ") + " UTC"), "".join(rows), sugg_html, news_html)

    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("wrote " + OUT)
    if not a.no_open:
        webbrowser.open("file://" + os.path.abspath(OUT))


if __name__ == "__main__":
    main()
