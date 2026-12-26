"""Use the monitor from your own code: here, print bargains under 20."""

import os

from vinted_monitor import Monitor

monitor = Monitor(
    token=os.environ["APIFY_TOKEN"],
    urls=["https://www.vinted.fr/catalog?search_text=carhartt%20jacket&order=newest_first"],
)

for item in monitor.check():
    if item["price"] is not None and item["price"] < 20:
        print(item["changeType"], item["price"], item["currency"], item["title"], item["url"])
