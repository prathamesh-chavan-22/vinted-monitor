"""Post listings to a Discord channel through a webhook."""

import json
import re
import time

from ._http import HttpError, request_json

WEBHOOK = re.compile(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+")
EMBEDS_PER_MESSAGE = 10  # Discord's limit
GREEN, ORANGE = 0x2ECC71, 0xE67E22


class DiscordError(Exception):
    """A message could not be posted. `undelivered` holds the listings that were not sent."""

    def __init__(self, message, undelivered):
        super().__init__(message)
        self.undelivered = undelivered


def check_webhook(url):
    if not WEBHOOK.fullmatch(url or ""):
        raise ValueError("this is not a Discord webhook URL (https://discord.com/api/webhooks/...)")


def _money(amount, currency):
    return "?" if amount is None else f"{amount:.2f} {currency or ''}".strip()


def embed(item):
    """One listing as a Discord embed."""
    currency = item.get("currency")
    price = _money(item.get("price"), currency)
    dropped = item.get("changeType") == "price_reduced"
    if dropped and item.get("previousPrice") is not None:
        price = f"~~{_money(item['previousPrice'], currency)}~~ {price}"
    if item.get("totalPrice") is not None:
        price += f"\n{_money(item['totalPrice'], currency)} with buyer protection"
    fields = [("Price", price), ("Brand", item.get("brand")), ("Size", item.get("size")),
              ("Condition", item.get("condition"))]
    out = {
        "title": (("Price drop: " if dropped else "") + (item.get("title") or "Vinted listing"))[:256],
        "url": item.get("url"),
        "color": ORANGE if dropped else GREEN,
        "fields": [{"name": n, "value": str(v)[:1024], "inline": True} for n, v in fields if v],
        "footer": {"text": item.get("domain") or "Vinted"},
    }
    if item.get("photoUrl"):
        out["thumbnail"] = {"url": item["photoUrl"]}
    return out


def _post(webhook, payload, attempts=4):
    for attempt in range(1, attempts + 1):
        try:
            return request_json("POST", webhook, payload, timeout=30)
        except HttpError as err:
            if attempt == attempts or not (err.status in (0, 429) or err.status >= 500):
                raise
            wait = 2**attempt
            if err.status == 429:
                try:
                    wait = float(json.loads(err.body)["retry_after"]) + 0.5
                except (KeyError, TypeError, ValueError):
                    pass
            time.sleep(min(wait, 60))


def send_discord(webhook, items):
    """Post listings, ten to a message.

    :raises DiscordError: when a message could not be posted; `undelivered` holds the listings still to send
    """
    check_webhook(webhook)
    items = list(items)
    for start in range(0, len(items), EMBEDS_PER_MESSAGE):
        batch = items[start : start + EMBEDS_PER_MESSAGE]
        try:
            _post(webhook, {"embeds": [embed(i) for i in batch], "allowed_mentions": {"parse": []}})
        except HttpError as err:
            raise DiscordError(f"Discord: {err}", items[start:]) from None
