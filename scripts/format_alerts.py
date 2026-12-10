"""Turn trader-alerts 'ALERT ...' lines (stdin) into a short Spanish Telegram message (stdout)."""
import re
import sys

PAT = re.compile(r"ALERT (\S+) (is|last) \$([\d.]+): at or (below|above) your \w+(?: \w+)? \$([\d.]+)(?: \((.*)\))?\.$")


def es(x):
    s = "{:,.2f}".format(x)
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def main():
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8", "replace").splitlines():
        m = PAT.match(line.strip())
        if not m:
            if line.startswith("ALERT"):
                out.append("🔔 " + line[6:])
            continue
        sym, live, price, side, level, note = m.groups()
        price, level = float(price), float(level)
        name, _, lvl = (note or sym).partition(", nivel ")
        verb = "ha bajado a" if side == "below" else "ha subido a"
        out.append("🔔 %s (%s) %s %s $%s\nTu alerta: %s $%s · %s%%" % (
            name, sym, verb, es(price), "" if live == "is" else " (último cierre)",
            es(level), (" · nivel " + lvl) if lvl else "", ("%+.1f" % ((price / level - 1) * 100)).replace(".", ",")))
    sys.stdout.buffer.write("\n\n".join(out).encode("utf-8"))


if __name__ == "__main__":
    main()
