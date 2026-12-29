# vinted-monitor

Watch **Vinted** searches and get new listings and price drops in **Discord**, or in your own **Python** code. Works with all 26 Vinted country sites and any search filter. No Vinted account, no browser, no Python dependencies.

The searching is done by the [Vinted Scraper on Apify](https://apify.com/xerneas_ftw/vinted), which I also make. It is a paid service, but cheap: see [Cost](#cost). This package starts it, waits, and passes on what changed.

## Quick start

1. Create a free [Apify](https://apify.com) account and copy your API token (Console > Settings > API & Integrations).
2. In Discord, open your channel's settings > Integrations > Webhooks, create a webhook and copy its URL.
3. Install and run:

```bash
pip install git+https://github.com/prathamesh-chavan-22/vinted-monitor

export APIFY_TOKEN="..."
export DISCORD_WEBHOOK_URL="..."
vinted-monitor --term "levi's 501" --country DE --price-to 40 --every 10
```

In Windows PowerShell, set the two values with `$env:APIFY_TOKEN = "..."` instead of `export`.

**The first check posts nothing.** It records what is already listed. From the second check on, you get what is new or cheaper.

To use brand, size, colour or condition filters, set them on the Vinted site and paste the address:

```bash
vinted-monitor --url "https://www.vinted.co.uk/catalog?search_text=barbour&price_to=50" --every 10
```

Without `DISCORD_WEBHOOK_URL`, listings are printed instead.

## Options

| Option | Meaning |
|---|---|
| `--url URL` | Vinted search page; repeat it for more searches |
| `--term WORDS` | keyword search; repeat it for more searches |
| `--country XX` | country site for `--term`, for example `FR`, `DE`, `UK`, `US` (default `FR`) |
| `--price-from`, `--price-to` | price range for `--term`, in the site's currency |
| `--every MINUTES` | keep running and check this often; without it, check once and stop |
| `--no-price-drops` | new listings only |
| `--name NAME` | keep this monitor apart from others that watch the same searches |
| `--max-charge USD` | the most one check may cost (default 0.10) |

## Use it in Python

```python
from vinted_monitor import Monitor, send_discord

monitor = Monitor(token="YOUR_APIFY_TOKEN", terms=["carhartt jacket"], country="FR", price_to=60)

items = monitor.check()   # only what changed since the last check
for item in items:
    print(item["changeType"], item["title"], item["price"], item["currency"], item["url"])

send_discord("YOUR_WEBHOOK_URL", items)
```

Each item is a dict with `title`, `brand`, `size`, `condition`, `price`, `totalPrice` (with buyer protection), `currency`, `url`, `photoUrl`, `changeType` (`new`, `price_reduced`, `price_increased`), `previousPrice` and [more](https://apify.com/xerneas_ftw/vinted).

## Run it without leaving a computer on

[`examples/github-actions.yml`](examples/github-actions.yml) checks every 15 minutes on GitHub Actions.

## Cost

Apify charges your account; this package is free.

- $0.15 per 1,000 listings reported. Unchanged listings are free.
- From 9 January 2027, also $0.05 per 1,000 searches checked (it starts at $0.20 and is lowered the same day).

| Monitor | Searches a month | Cost a month with both charges |
|---|---|---|
| 1 search every 10 minutes, 50 new listings a day | 4,320 | about $1.10 |
| 5 searches every 15 minutes, 200 new listings a day | 14,400 | about $3.80 |

Apify's free plan includes $5 of usage a month. Prices can change: the [Store page](https://apify.com/xerneas_ftw/vinted) has the current ones.

## Good to know

- Vinted seems to refresh its search results every few minutes, not every second. Checking more often than about every 5 minutes mostly costs more without finding more.
- Use narrow searches. A broad one such as "nike" on vinted.fr can bring hundreds of new listings in a few minutes, and each one is posted and paid for.
- If Discord is down, unsent listings are kept and posted after the next check, as long as the monitor keeps running.
- A price drop is seen when the listing is on the pages that are read again, which are the newest ones. Drops on old listings can be missed.
- Keep the token and the webhook URL secret. Anyone with the webhook URL can post in your channel.
- It only reads public search pages. It does not log in, buy or message, and seller names are not collected.

## Use it with Claude, Cursor and other AI apps (MCP)

The Vinted Scraper behind this package works as a tool in any AI app that supports MCP, through Apify's own MCP server. Add this address as a remote MCP server (in Claude: a custom connector) and sign in to Apify when asked:

```
https://mcp.apify.com?tools=xerneas_ftw/vinted
```

In Claude Code:

```bash
claude mcp add --transport http apify "https://mcp.apify.com?tools=xerneas_ftw/vinted"
```

Then ask, for example:

> Find 20 Levi's 501 listings on Vinted France under €30 and list the cheapest first.

Each request starts a normal run in your Apify account at the usual price, so say how many results you want.

## FAQ

**Is there an official Vinted API for this?** Vinted offers an integration for its Pro sellers. I know of no official API for searching listings.

**Can it buy items for me?** No.

## Tests

```bash
pip install pytest
pytest
```

---

Unofficial. Not affiliated with Vinted, Discord or Apify. You are responsible for following the terms and laws that apply to you. MIT license.
