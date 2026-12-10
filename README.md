# stock-dashboard

Track a few companies: price alerts on Telegram (running on GitHub Actions, so your PC can be off),
a daily news + suggestions digest, and a local HTML dashboard.

Built on [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT, see
`.claude/skills/LICENSE-day-trader-skill`). Included skills: `trader-alerts`, `trader-news`,
`trader-scanner`, `trader-analyst`. Data is free and delayed (Yahoo, SEC). Not financial advice.

## Privacy

This repo is public. Your real watchlist and alerts never go into it:

- On GitHub they live in **Actions secrets** (`ALERTS_JSON`, `WATCHLIST_JSON`).
- On your PC they live in `trader/`, which is in `.gitignore`.
- The `examples/` folder only holds sample data.

## Setup

1. Create a Telegram bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and copy the token.
2. Send any message to your bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. In the repo: Settings → Secrets and variables → Actions → New repository secret:

| Secret | Value |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | the bot token |
| `TELEGRAM_CHAT_ID` | your chat id |
| `ALERTS_JSON` | your alert rules (format: `examples/alerts.example.json`) |
| `WATCHLIST_JSON` | your companies (format: `examples/watchlist.example.json`) |
| `SEC_USER_AGENT` | optional, `"Name email"`, adds SEC filings to the news |

4. Actions → `price-alerts` → Run workflow, to test it.

## Alert rules

| type | fields | rings when |
| --- | --- | --- |
| `above` | `price` | price ≥ price |
| `below` | `price` | price ≤ price |
| `pct_move` | `pct`, optional `direction` | moved pct % from the previous close (once a day) |

Add `"rearm": true` to `above`/`below` to ring again after the price goes back. Each alert rings once otherwise.

## Workflows

- `price-alerts`: every 15 min, Mon–Fri, around NYSE hours. GitHub may delay scheduled runs by a few minutes.
- `daily-digest`: 13:00 UTC Mon–Fri. News for your watchlist and chart-setup suggestions from ~5,900 US stocks.

## Local dashboard

```bash
pip install openpyxl pynacl
python scripts/import_xlsx.py path/to/alertas.xlsx   # sheet 1 = companies, sheet 2 = your alerts
python scripts/sync_secrets.py                       # push the alerts to the GitHub secrets
python scripts/server.py                             # open the dashboard with editable alerts
```

`scripts/server.py` serves the page on http://127.0.0.1:8765 (this PC only). From the table you can
edit (✏️), delete (🗑) or add alerts with the bell 🔔; "+ Añadir compañía" searches by name and adds a company. Each change updates `trader/companies.json`
and the GitHub secrets at once. Re-importing the Excel overwrites those edits.
`python scripts/dashboard.py` still builds a read-only `dashboard.html`.

The table shows price, day / 1-month change, distance from the 52-week high, next earnings date,
three suggested buy levels and whether each company still has an alert waiting.

Suggested levels come from the stock's own last 12 months of daily closes (`scripts/levels.py`):
**aceptable** = 35th percentile, **muy bueno** = 15th percentile (at most 5% under the 200-day average),
**excelente** = 3rd percentile, near the 52-week low. Technical only, not advice.

Your alert prices map to levels like this: 1 alert = excelente; 2 = muy bueno + excelente;
3 = aceptable + muy bueno + excelente.

With Claude Code open in this folder you can also use the skills directly, e.g. `/trader-analyst AAPL`.
