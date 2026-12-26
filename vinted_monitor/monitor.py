"""Run the Vinted actor on Apify and return what changed since the last check."""

import logging
import time

from ._http import HttpError, request_json

API = "https://api.apify.com/v2"
ACTOR = "xerneas_ftw~vinted"
RUN_TIMEOUT_SECS = 600
PAGE = 1000

log = logging.getLogger("vinted_monitor")


class ApifyError(Exception):
    """A check could not be started or finished. `fatal` means that trying again will not help."""

    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal


class Monitor:
    """A set of Vinted searches that are checked together.

    The last state of each search is kept in your Apify account, so a monitor can stop and continue later,
    or run from another computer. The first check of a search only records what is there and returns nothing.

    :param token: Apify API token (Console > Settings > API & Integrations)
    :param urls: Vinted search page URLs, from any country site; every filter in the URL is kept
    :param terms: keywords, searched on the `country` site
    :param country: two-letter country site for `terms`, for example "FR", "UK" or "US"
    :param price_from: lowest price for `terms`, in the site's currency
    :param price_to: highest price for `terms`, in the site's currency
    :param name: keeps this monitor's memory apart from other monitors that watch the same searches
    :param max_charge_usd: the most one check may cost
    """

    def __init__(self, token, urls=(), terms=(), country="FR", price_from=None, price_to=None, name=None,
                 max_charge_usd=0.10):
        if not token:
            raise ValueError("an Apify API token is needed")
        if isinstance(urls, str) or isinstance(terms, str):
            raise TypeError("urls and terms must be lists, not a single string")
        if not urls and not terms:
            raise ValueError("give at least one search URL or keyword")
        self._headers = {"Authorization": f"Bearer {token}"}
        self.max_charge_usd = max_charge_usd
        options = {
            "searchUrls": list(urls),
            "searchTerms": list(terms),
            "country": country.upper(),
            "priceFrom": price_from,
            "priceTo": price_to,
            "snapshotStoreName": name,
        }
        self.input = {k: v for k, v in options.items() if v not in (None, [])}
        self.input["onlyChanges"] = True

    def check(self):
        """Run one check.

        :returns: a list of listings (dicts); `changeType` is "new", "price_reduced" or "price_increased"
        :raises ApifyError: when the check could not be started or finished
        """
        # Not repeated on an error: the run may have started, and a second one would be charged again.
        run = self._call(
            "POST",
            f"/acts/{ACTOR}/runs?timeout={RUN_TIMEOUT_SECS}&maxTotalChargeUsd={self.max_charge_usd}",
            self.input,
        )["data"]
        deadline = time.monotonic() + RUN_TIMEOUT_SECS + 120
        while not run.get("finishedAt"):
            if time.monotonic() > deadline:
                raise ApifyError(f"run {run['id']} did not finish in time")
            run = self._get(f"/actor-runs/{run['id']}?waitForFinish=45")["data"]

        # Read the rows of a failed run too: they are saved, and the next check will not report them again.
        items = self._items(run["defaultDatasetId"])
        if run["status"] != "SUCCEEDED":
            message = f"run {run['id']} ended as {run['status']}: {run.get('statusMessage') or 'no message'}"
            if not items:
                raise ApifyError(message)
            log.warning("%s; using the %d listings it saved", message, len(items))
        return items

    def _items(self, dataset_id):
        items = []
        while True:
            page = self._get(f"/datasets/{dataset_id}/items?clean=1&limit={PAGE}&offset={len(items)}")
            items += page
            if len(page) < PAGE:
                return items

    def _get(self, path, attempts=4):
        for attempt in range(1, attempts + 1):
            try:
                return self._call("GET", path)
            except ApifyError as err:
                if err.fatal or attempt == attempts:
                    raise
                time.sleep(2**attempt)

    def _call(self, method, path, payload=None):
        try:
            return request_json(method, API + path, payload, self._headers)
        except HttpError as err:
            hint = {401: "Apify did not accept the token", 402: "the Apify account has no credit left"}.get(err.status)
            fatal = 400 <= err.status < 500 and err.status not in (408, 429)
            raise ApifyError(f"{hint} ({err})" if hint else str(err), fatal=fatal) from None
