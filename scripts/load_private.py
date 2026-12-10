"""Write trader/alerts.json and trader/watchlist.json from the ALERTS_JSON and WATCHLIST_JSON
environment variables (GitHub Actions secrets), so real data never lives in the public repo."""
import json
import os
import sys

os.makedirs("trader", exist_ok=True)
for env, path in (("ALERTS_JSON", "trader/alerts.json"), ("WATCHLIST_JSON", "trader/watchlist.json")):
    raw = os.environ.get(env, "").strip()
    if not raw:
        print("%s is empty: skipped %s" % (env, path))
        continue
    try:
        doc = json.loads(raw)
    except ValueError as e:
        sys.exit("%s is not valid JSON: %s" % (env, e))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    print("wrote %s" % path)
