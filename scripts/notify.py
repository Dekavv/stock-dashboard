"""Send stdin (or a file) to Telegram. Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
Usage: python scripts/notify.py [file] [--title TEXT]"""
import argparse
import json
import os
import sys
import urllib.request

LIMIT = 4000  # Telegram caps a message at 4096 characters


def chunks(text, size=LIMIT):
    out, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            out.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) > size:
            out.append(cur)
            cur = ""
        cur += line
    if cur.strip():
        out.append(cur)
    return out


def send(token, chat, text):
    data = json.dumps({"chat_id": chat, "text": text, "disable_web_page_preview": True}).encode()
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.buffer.read().decode("utf-8", "replace")
    if a.title:
        text = a.title + "\n\n" + text
    if not text.strip():
        print("nothing to send")
        return 0
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print(text)
        print("(TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: printed instead of sent)")
        return 0
    for part in chunks(text):
        send(token, chat, part)
    print("sent %d message(s)" % len(chunks(text)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
