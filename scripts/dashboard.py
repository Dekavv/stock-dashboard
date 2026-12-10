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
            reached = p <= v
            tip = "Tu alerta en este nivel: %s" % money(mine) if mine else "Sin alerta tuya en este nivel"
            cells.append("<td class='num lvl %s' data-v='%s' title='%s'>%s%s</td>" % (
                "reached" if reached else "", v, esc(tip), money(v),
                "<br><small>tuya %s</small>" % money(mine) if mine else ""))
        state, icon, tip = alert_status(p, c.get("alerts", []))
        mine_txt = " / ".join(money(a) for a in c.get("alerts", [])) or "—"
        warn = "" if lv["reliable"] else " <span class='warn' title='Solo %d días de historial: niveles poco fiables'>⚠</span>" % lv["days"]
        rows.append(
            "<tr data-alert='%s' data-sym='%s' data-alerts='%s'><td><b>%s</b>%s<br><small>%s</small></td>"
            "<td class='num' data-v='%s'><b>%s</b></td>%s%s%s"
            "<td class='num' data-v='%s'>%.1f%%</td><td data-v='%s'>%s</td>%s"
            "<td class='num' data-v='%s'><span class='mine'>%s</span> "
            "<span class='live-only'><button class='ic' onclick='edit(this)' title='Editar alertas'>✏️</button>"
            "<button class='ic' onclick='del(this)' title='Eliminar alertas'>🗑</button></span></td>"
            "<td class='center' data-v='%s' title='%s'>%s</td></tr>" % (
                state, esc(sym), esc(json.dumps(c.get("alerts", []))), esc(c["name"]), warn, esc(sym), p, money(p),
                signed(lv["change"], money_fmt=True), signed(lv["change_pct"], "%"), signed(lv["month_pct"], "%"),
                lv["from_high_pct"], lv["from_high_pct"], esc(sort_date(c.get("earnings"))),
                esc(c.get("earnings") or "-"), "".join(cells),
                max(c.get("alerts") or [0]), mine_txt, state, esc(tip), icon))
    return "".join(rows)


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
    news_html = "".join(
        "<li><span class='tag'>%s</span> <a href='%s' target='_blank' rel='noopener'>%s</a> "
        "<small>%s · %s</small></li>" % (esc(i.get("ticker")), esc(i.get("link")), esc(i.get("title")),
                                         esc(i.get("source")), esc((i.get("time") or "")[:16].replace("T", " ")))
        for i in items) or "<li>Sin noticias en las últimas 48 h.</li>"

    sugg = load("trader/suggestions.json", {}).get("hits", [])
    sugg_html = "".join(
        "<li><b>%s</b> %s <small>%s</small></li>" % (
            esc(h.get("symbol")), esc(h.get("name") or ""), esc(", ".join(h.get("setups", []))))
        for h in sugg[:20]) or ("<li>Aún no hay sugerencias. Llegan cada día por Telegram, o ejecuta: "
                                "<code>python .claude/skills/trader-scanner/scan.py daily --out "
                                "trader/suggestions.json</code></li>")

    counts = {k: 0 for k in ("on", "part", "hit", "none")}
    for c in companies:
        if c.get("yahoo") in levels:
            counts[alert_status(levels[c["yahoo"]]["price"], c.get("alerts", []))[0]] += 1

    page = TEMPLATE % {
        "updated": esc(lv.get("updated", "")),
        "rows": company_rows(companies, levels),
        "on": counts["on"] + counts["part"], "hit": counts["hit"], "none": counts["none"],
        "news": news_html, "sugg": sugg_html,
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("wrote " + OUT)
    if not a.no_open:
        webbrowser.open("file://" + os.path.abspath(OUT))


TEMPLATE = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Stock dashboard</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--mut:#6b7280;--line:#e5e7eb;--up:#13804a;--down:#c8323c;--hl:#e8f6ee}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1d2129;--fg:#e4e7ec;--mut:#9aa3af;--line:#2b303a;--up:#4cc38a;--down:#f0717a;--hl:#173526}}
body{font:14px/1.4 system-ui,sans-serif;margin:0;padding:20px;background:var(--bg);color:var(--fg)}
h1{margin:0 0 4px;font-size:22px} h2{font-size:16px;margin:0 0 10px} small,.mut{color:var(--mut)}
.card{background:var(--card);border-radius:10px;padding:16px;box-shadow:0 1px 3px #0002;margin-bottom:16px}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:12px 0}
.bar button,.bar input,.bar select{font:inherit;padding:5px 10px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
.bar button.on{background:var(--fg);color:var(--bg)}
.wrap{overflow-x:auto} table{width:100%%;border-collapse:collapse;white-space:nowrap}
th{position:sticky;top:0;background:var(--card);cursor:pointer;text-align:left;font-weight:600;font-size:12px;color:var(--mut)}
td,th{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th.grp{text-align:center;border-bottom:2px solid var(--line)} .num{text-align:right;font-variant-numeric:tabular-nums} .center{text-align:center}
.up{color:var(--up)} .down{color:var(--down)} .lvl.reached{background:var(--hl);font-weight:600}
.warn{color:#d48806;cursor:help} .tag{font-size:12px;padding:1px 6px;border-radius:4px;background:#8882}
.live-only{display:none!important} body.live .live-only{display:inline-flex!important;gap:6px}
.ic{border:0;background:none;cursor:pointer;padding:0 2px;font-size:13px} .ic:hover{transform:scale(1.2)}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(380px,1fr))} ul{padding-left:18px;margin:0} li{margin:6px 0}
</style></head><body>
<h1>Stock dashboard</h1><div class="mut">Precios de Yahoo, actualizados <b id="upd" data-iso="%(updated)s">%(updated)s</b>. Datos con retraso; no es asesoramiento financiero.</div>
<div class="card" style="margin-top:14px">
<div class="bar"><input id="q" placeholder="Buscar…" oninput="filt()">
<button class="on" data-f="all" onclick="setf(this)">Todas</button>
<button data-f="on" onclick="setf(this)">✅ Con alerta activa (%(on)s)</button>
<button data-f="hit" onclick="setf(this)">🔔 Alcanzadas (%(hit)s)</button>
<button data-f="none" onclick="setf(this)">— Sin alerta (%(none)s)</button>
<span class="live-only"><input id="nsym" placeholder="Ticker (p. ej. KO)" size="12">
<input id="nal" placeholder="Alertas: 60; 55" size="14"><button onclick="add()">➕ Añadir</button></span>
<span id="msg" class="mut"></span>
<label class="mut" style="margin-left:auto">Ordenar por
<select id="sort" onchange="applySort()">
<option value="3:1" selected>%% día (menor a mayor)</option><option value="3:0">%% día (mayor a menor)</option>
<option value="4:1">%% 1 mes (menor a mayor)</option><option value="4:0">%% 1 mes (mayor a menor)</option>
<option value="5:1">Desde máx. 52s (más caída primero)</option>
<option value="6:1">Próximos resultados</option>
<option value="0:1">Compañía (A-Z)</option><option value="1:0">Precio (mayor a menor)</option>
</select></label></div>
<div class="wrap"><table id="t"><thead>
<tr><th colspan="7"></th><th colspan="3" class="grp">Niveles sugeridos (verde = precio actual ya en la zona)</th><th colspan="2"></th></tr>
<tr><th>Compañía</th><th class="num">Precio</th><th class="num">Var.</th><th class="num">%% día</th><th class="num">%% 1 mes</th>
<th class="num">Desde máx. 52s</th><th>Resultados</th>
<th class="num">Aceptable</th><th class="num">Muy bueno</th><th class="num">Excelente</th>
<th class="num">Tus alertas</th><th>Alerta</th></tr></thead><tbody>%(rows)s</tbody></table></div>
<p class="mut"><small>Cómo se calculan los niveles: con los cierres diarios de los últimos 12 meses. Aceptable = el precio estuvo así de bajo o más el 35%% de los días;
muy bueno = el 15%% (y como mucho un 5%% por debajo de la media de 200 días); excelente = el 3%%, cerca del mínimo anual. ⚠ = menos de 120 días de historial.</small></p>
</div>
<div class="grid">
<div class="card"><h2>Noticias (48 h)</h2><ul>%(news)s</ul></div>
<div class="card"><h2>Sugerencias de compañías nuevas (patrones de gráfico)</h2><ul>%(sugg)s</ul></div>
</div>
<script>
let F='all';
function setf(b){document.querySelectorAll('.bar button').forEach(x=>x.classList.remove('on'));b.classList.add('on');F=b.dataset.f;filt()}
function filt(){const q=document.getElementById('q').value.toLowerCase();
 document.querySelectorAll('#t tbody tr').forEach(r=>{const a=r.dataset.alert;
  const okF=F==='all'||(F==='on'&&(a==='on'||a==='part'))||a===F;
  r.style.display=okF&&r.textContent.toLowerCase().includes(q)?'':'none'})}
function sortBy(i,asc){const tb=document.querySelector('#t tbody');const rows=[...tb.rows];
 rows.sort((a,b)=>{const x=a.cells[i].dataset.v??a.cells[i].textContent,y=b.cells[i].dataset.v??b.cells[i].textContent;
  const nx=parseFloat(x),ny=parseFloat(y);
  if(isNaN(nx)!==isNaN(ny))return isNaN(nx)?1:-1;
  const c=(!isNaN(nx)&&!isNaN(ny))?nx-ny:String(x).localeCompare(String(y));return asc?c:-c});
 rows.forEach(r=>tb.appendChild(r))}
function applySort(){const el=document.getElementById('sort');localStorage.sortDash=el.value;const [i,a]=el.value.split(':');sortBy(+i,a==='1')}
if(localStorage.sortDash)document.getElementById('sort').value=localStorage.sortDash;
const upd=document.getElementById('upd');if(upd.dataset.iso){const d=new Date(upd.dataset.iso);
 if(!isNaN(d))upd.textContent=d.toLocaleString('es-ES',{dateStyle:'medium',timeStyle:'short'})+' (tu hora)'}
const H={'Content-Type':'application/json','X-Dashboard':'1'};
fetch('/api/ping',{headers:H}).then(r=>r.ok&&document.body.classList.add('live')).catch(()=>{});
function msg(t){document.getElementById('msg').textContent=t}
function parse(t){return t.split(/;|\\/|,\\s+|\\s+/).map(x=>x.trim().replace(',','.')).filter(Boolean).map(Number)}
async function save(sym,alerts,url){msg('Guardando y subiendo a GitHub…');
 const r=await fetch(url||'/api/alerts',{method:'POST',headers:H,body:JSON.stringify({symbol:sym,alerts})});
 const j=await r.json().catch(()=>({error:'respuesta no válida'}));
 if(!r.ok||j.error){msg('Error: '+(j.error||r.status));return}
 location.reload()}
function edit(b){const tr=b.closest('tr'),td=b.closest('td');const cur=JSON.parse(tr.dataset.alerts);
 td.innerHTML="<input size='12' value='"+cur.join('; ')+"'> <button class='ic' title='Guardar'>💾</button><button class='ic' title='Cancelar'>✖</button>";
 const [inp,ok,no]=td.querySelectorAll('input,button');inp.focus();
 const go=()=>{const v=parse(inp.value);if(v.some(isNaN)){msg('Precio no válido: usa números separados por ;');return}save(tr.dataset.sym,v)};
 ok.onclick=go;inp.onkeydown=e=>{if(e.key==='Enter')go();if(e.key==='Escape')location.reload()};no.onclick=()=>location.reload()}
function del(b){const tr=b.closest('tr');if(confirm('¿Eliminar todas las alertas de '+tr.dataset.sym+'?'))save(tr.dataset.sym,[])}
function add(){const s=document.getElementById('nsym').value.trim().toUpperCase();const v=parse(document.getElementById('nal').value);
 if(!s){msg('Escribe un ticker');return} if(v.some(isNaN)){msg('Precio no válido: usa números separados por ;');return}
 save(s,v,'/api/add')}
document.querySelectorAll('#t thead tr:last-child th').forEach((th,i)=>{let asc=false;th.onclick=()=>{asc=!asc;sortBy(i,asc)}});
applySort();
</script></body></html>"""


if __name__ == "__main__":
    main()
