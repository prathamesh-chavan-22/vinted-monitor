"""One JSON request with the standard library."""

import json
import urllib.error
import urllib.request

USER_AGENT = "vinted-monitor (+https://apify.com/xerneas_ftw/vinted)"


class HttpError(Exception):
    """The server answered with an error (status > 0) or could not be reached (status 0)."""

    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:300]}" if status else body)
        self.status = status
        self.body = body


def request_json(method, url, payload=None, headers=None, timeout=90):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
    except urllib.error.HTTPError as err:
        raise HttpError(err.code, err.read().decode("utf-8", "replace")) from None
    except OSError as err:  # DNS, refused, reset, timeout
        raise HttpError(0, f"network error: {err}") from None
    return json.loads(raw) if raw else None
