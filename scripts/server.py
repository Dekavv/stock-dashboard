"""Local dashboard with editable alerts.

Serves dashboard.html on http://127.0.0.1:8765 (only this PC). Editing, adding or deleting alerts in
the table saves trader/companies.json, pushes the GitHub secrets (sync_secrets.py) and rebuilds the page.

Usage: python scripts/server.py [--port 8765] [--no-refresh]
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import import_xlsx  # noqa: E402  (set_alerts)
import levels as levels_mod  # noqa: E402
import company_info  # noqa: E402
import time  # noqa: E402
import urllib.parse  # noqa: E402

INFO_CACHE = {}

COMPANIES, LEVELS, PAGE = "trader/companies.json", "trader/levels.json", "dashboard.html"
LOCK = threading.Lock()
VERSION = {"n": 0}
OPEN_EVERY = int(os.environ.get("DASH_REFRESH", 5 * 60))
CLOSED_EVERY, NEWS_EVERY = 60 * 60, 15 * 60


def market_open():
    sys.path.insert(0, os.path.join(HERE, "..", ".claude", "skills", "trader-alerts"))
    import datetime as dt
    import alerts  # the skill knows NYSE hours and holidays
    return alerts.market_status(dt.datetime.now(dt.timezone.utc))["open"]


def refresher():
    """Refresh prices every 5 min while the NYSE is open (hourly when closed), news every 15 min."""
    import time
    last_news = time.time()
    while True:
        try:
            is_open = market_open()
        except Exception:
            is_open = True
        time.sleep(OPEN_EVERY if is_open else CLOSED_EVERY)
        news = time.time() - last_news >= NEWS_EVERY
        try:
            subprocess.run([sys.executable, os.path.join(HERE, "levels.py")], check=False,
                           stdout=subprocess.DEVNULL)
            with LOCK:
                rebuild(news=news)
                VERSION["n"] += 1
            if news:
                last_news = time.time()
            print("refrescado %s(%s)" % ("con noticias " if news else "", time.strftime("%H:%M")))
        except Exception as e:
            print("error al refrescar: %s" % e)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def rebuild(news=False):
    args = [sys.executable, os.path.join(HERE, "dashboard.py"), "--no-open", "--no-refresh"]
    if not news:
        args.append("--no-news")
    subprocess.run(args, check=False)


def sync():
    p = subprocess.run([sys.executable, os.path.join(HERE, "sync_secrets.py")], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("no se pudo subir a GitHub: " + (p.stderr.strip().splitlines() or ["?"])[-1])


def clean_prices(raw):
    if not isinstance(raw, list) or len(raw) > 10:
        raise ValueError("lista de precios no válida")
    out = [float(x) for x in raw]
    if any(p <= 0 for p in out):
        raise ValueError("los precios deben ser mayores que 0")
    return out


def set_alerts(sym, prices):
    doc = load(COMPANIES, {"companies": []})
    for c in doc["companies"]:
        if (c.get("yahoo") or "").upper() == sym:
            import_xlsx.set_alerts(c, prices)
            save(COMPANIES, doc)
            return c
    raise KeyError("%s no está en la tabla" % sym)


def add_company(sym, prices):
    doc = load(COMPANIES, {"companies": []})
    if any((c.get("yahoo") or "").upper() == sym for c in doc["companies"]):
        return set_alerts(sym, prices)
    try:
        res = levels_mod.chart(sym)
    except Exception:
        raise KeyError("Yahoo no conoce el ticker %s" % sym)
    meta = res["meta"]
    c = {"name": meta.get("longName") or meta.get("shortName") or sym, "symbol": sym, "yahoo": sym,
         "earnings": None, "in_watchlist": True}
    import_xlsx.set_alerts(c, prices)
    doc["companies"].append(c)
    lv = load(LEVELS, {"levels": {}})
    lv["levels"][sym] = levels_mod.analyse(res)
    save(LEVELS, lv)
    save(COMPANIES, doc)
    return c


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, doc):
        body = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _trusted(self):
        # a custom header forces a CORS preflight, which this server never approves: other sites can't call it
        return self.headers.get("X-Dashboard") == "1"

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(url.query)
        if url.path in ("/api/search", "/api/info"):
            if not self._trusted():
                return self._json(403, {"error": "no permitido"})
            try:
                if url.path == "/api/search":
                    q = (qs.get("q") or [""])[0].strip()[:40]
                    return self._json(200, {"results": company_info.search(q) if len(q) >= 2 else []})
                sym = (qs.get("sym") or [""])[0].strip().upper()[:15]
                hit = INFO_CACHE.get(sym)
                if not hit or time.time() - hit[0] > 600:
                    i = company_info.info(sym)
                    i["suggested"] = levels_mod.analyse(levels_mod.chart(sym))["suggested"]
                    hit = INFO_CACHE[sym] = (time.time(), i)
                return self._json(200, hit[1])
            except Exception as e:
                return self._json(502, {"error": "Yahoo no respondió para esa consulta (%s)" % type(e).__name__})
        if self.path == "/api/version":
            return self._json(200, {"v": VERSION["n"]})
        if self.path == "/api/ping":
            return self._json(200 if self._trusted() else 403, {"ok": self._trusted()})
        if self.path.split("?")[0] in ("/", "/dashboard.html"):
            try:
                body = open(PAGE, "rb").read()
            except OSError:
                return self._json(404, {"error": "dashboard.html no existe"})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        self._json(404, {"error": "no encontrado"})

    def do_POST(self):
        if not self._trusted() or self.path not in ("/api/alerts", "/api/add"):
            return self._json(403, {"error": "no permitido"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
            sym = str(req.get("symbol", "")).strip().upper()
            if not sym or len(sym) > 15:
                raise ValueError("ticker no válido")
            prices = clean_prices(req.get("alerts", []))
            with LOCK:
                c = (add_company if self.path == "/api/add" else set_alerts)(sym, prices)
                sync()
                rebuild()
                VERSION["n"] += 1
            print("%s %s -> %s" % (self.path, sym, c["alerts"]))
            self._json(200, {"ok": True, "alerts": c["alerts"]})
        except (ValueError, KeyError, RuntimeError) as e:
            self._json(400, {"error": str(e).strip("'\"")})

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-refresh", action="store_true", help="skip fresh prices and news at start")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(COMPANIES):
        sys.exit("No companies: run python scripts/import_xlsx.py your-file.xlsx first.")
    if a.no_refresh:
        rebuild()
    else:
        print("Actualizando precios y noticias (unos 30-60 s)…")
        subprocess.run([sys.executable, os.path.join(HERE, "dashboard.py"), "--no-open"], check=False)
    url = "http://127.0.0.1:%d/" % a.port
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print("Dashboard en %s  (Ctrl+C para salir)" % url)
    if not a.no_browser:
        webbrowser.open(url)
    threading.Thread(target=refresher, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
