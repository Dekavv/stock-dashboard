"""Build the alert rules and watchlist from trader/companies.json and store them as GitHub Actions
secrets (ALERTS_JSON, WATCHLIST_JSON). Also writes trader/alerts.json and trader/watchlist.json.

The GitHub token comes from Git Credential Manager (`git credential fill`), or GH_TOKEN.
Usage: python scripts/sync_secrets.py [--repo OWNER/NAME] [--dry-run]
Needs: pip install pynacl
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import urllib.request

LABEL = {"aceptable": "aceptable", "muy_bueno": "muy bueno", "excelente": "excelente", "extra": "extra"}


def build(companies):
    rules, hits = [], []
    for c in companies:
        sym = c.get("yahoo")
        if not sym:
            continue
        hits.append({"symbol": sym, "name": c["name"]})
        level_of = {}
        for k, v in c.get("my_levels", {}).items():
            for p in (v if isinstance(v, list) else [v]):
                level_of[p] = LABEL[k]
        for p in c.get("alerts", []):
            rid = "%s-below-%s" % (re.sub(r"[^a-z0-9]", "", sym.lower()), ("%g" % p).replace(".", "_"))
            rules.append({"id": rid, "symbol": sym, "type": "below", "price": p, "rearm": True,
                          "note": "%s, nivel %s" % (c["name"], level_of.get(p, "?"))})
    return {"rules": rules}, {"hits": hits}


def token():
    if os.environ.get("GH_TOKEN"):
        return os.environ["GH_TOKEN"]
    out = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                         capture_output=True, text=True).stdout
    return next(l[9:] for l in out.splitlines() if l.startswith("password="))


def repo_from_remote():
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?\s*$", url)
    return m.group(1) if m else None


def put_secrets(repo, secrets):
    from nacl import encoding, public
    h = {"Authorization": "Bearer " + token(), "Accept": "application/vnd.github+json"}
    base = "https://api.github.com/repos/%s/actions/secrets" % repo
    key = json.load(urllib.request.urlopen(urllib.request.Request(base + "/public-key", headers=h)))
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    for name, value in secrets.items():
        enc = base64.b64encode(box.encrypt(value.encode())).decode()
        req = urllib.request.Request(base + "/" + name, method="PUT", headers=h,
                                     data=json.dumps({"encrypted_value": enc, "key_id": key["key_id"]}).encode())
        urllib.request.urlopen(req)
        print("secret %s updated (%d bytes)" % (name, len(value)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    companies = json.load(open("trader/companies.json", encoding="utf-8"))["companies"]
    alerts, watch = build(companies)
    for path, doc in (("trader/alerts.json", alerts), ("trader/watchlist.json", watch)):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
    print("%d alert rules, %d companies" % (len(alerts["rules"]), len(watch["hits"])))
    if a.dry_run:
        return 0
    repo = a.repo or repo_from_remote()
    if not repo:
        sys.exit("no --repo and no GitHub origin remote")
    put_secrets(repo, {"ALERTS_JSON": json.dumps(alerts, ensure_ascii=False, separators=(",", ":")),
                       "WATCHLIST_JSON": json.dumps(watch, ensure_ascii=False, separators=(",", ":"))})
    return 0


if __name__ == "__main__":
    sys.exit(main())
