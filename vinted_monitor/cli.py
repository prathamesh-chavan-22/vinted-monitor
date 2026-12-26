"""The `vinted-monitor` command."""

import argparse
import logging
import os
import sys
import time

from .discord import DiscordError, check_webhook, send_discord
from .monitor import ApifyError, Monitor

log = logging.getLogger("vinted_monitor")


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="vinted-monitor",
        description="Watch Vinted searches and post new listings and price drops to Discord.",
        epilog="Set APIFY_TOKEN, and DISCORD_WEBHOOK_URL to post to Discord. Without a webhook, listings are printed.",
    )
    p.add_argument("--url", action="append", default=[], help="Vinted search page URL (repeat for more searches)")
    p.add_argument("--term", action="append", default=[], help="keyword to search (repeat for more searches)")
    p.add_argument("--country", default="FR", help="country site for --term, for example FR, DE, UK, US (default FR)")
    p.add_argument("--price-from", type=int, help="lowest price for --term")
    p.add_argument("--price-to", type=int, help="highest price for --term")
    p.add_argument("--every", type=float, metavar="MINUTES", help="keep running and check this often (default: check once)")
    p.add_argument("--no-price-drops", action="store_true", help="report new listings only")
    p.add_argument("--name", help="keep this monitor's memory apart from your other monitors")
    p.add_argument("--max-charge", type=float, default=0.10, metavar="USD", help="most one check may cost (default 0.10)")
    args = p.parse_args(argv)
    if not args.url and not args.term:
        p.error("give at least one --url or --term")
    if args.every is not None and args.every < 1:
        p.error("--every must be at least 1 minute")
    return args


def deliver(items, webhook):
    if webhook:
        send_discord(webhook, items)
        return
    for i in items:
        label = "PRICE DROP" if i["changeType"] == "price_reduced" else "NEW"
        print(f"{label}  {i.get('price')} {i.get('currency')}  {i.get('title')}  {i.get('url')}", flush=True)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    try:
        if webhook:
            check_webhook(webhook)
        monitor = Monitor(os.environ.get("APIFY_TOKEN"), args.url, args.term, args.country, args.price_from,
                          args.price_to, args.name, args.max_charge)
    except ValueError as err:
        log.error("%s", err)
        return 2

    wanted = {"new"} if args.no_price_drops else {"new", "price_reduced"}
    # Listings Discord did not accept yet. Each change is reported by Apify only once, so they are kept for the next round.
    waiting = []
    while True:
        started = time.monotonic()
        ok = True
        try:
            found = [i for i in monitor.check() if i.get("changeType") in wanted]
            log.info("%d new or cheaper listing(s)", len(found))
            waiting += found
        except ApifyError as err:
            log.error("Check failed: %s", err)
            if err.fatal:
                return 1
            ok = False
        try:
            deliver(waiting, webhook)
            waiting = []
        except DiscordError as err:
            waiting = err.undelivered
            log.error("%s; %d listing(s) not posted", err, len(waiting))
            ok = False
        if args.every is None:
            return 0 if ok else 1
        time.sleep(max(0, args.every * 60 - (time.monotonic() - started)))


def run():
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
