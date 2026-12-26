import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from vinted_monitor import ApifyError, DiscordError, Monitor, cli, discord, monitor, send_discord

HOOK = "https://discord.com/api/webhooks/123/abc-DEF_1"


def listing(n, change="new", **extra):
    return {"id": str(n), "title": f"Item {n}", "url": f"https://www.vinted.fr/items/{n}", "price": 10, "currency": "EUR",
            "totalPrice": 11.2, "changeType": change, "brand": "Nike", "size": None, **extra}


class Server:
    """A real local HTTP server; `answers` maps "METHOD /path" to a list of (status, body), the last one repeating."""

    def __init__(self):
        self.answers, self.seen = {}, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                key = f"{self.command} {self.path.split('?')[0]}"
                outer.seen.append((key, self.path, json.loads(body) if body else None, dict(self.headers)))
                queue = outer.answers[key]
                status, data = queue.pop(0) if len(queue) > 1 else queue[0]
                raw = b"" if data is None else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _do

            def log_message(self, *a):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def count(self, prefix):
        return sum(k.startswith(prefix) for k, *_ in self.seen)


@pytest.fixture
def srv(monkeypatch):
    s = Server()
    monkeypatch.setattr(monitor, "API", s.url)
    monkeypatch.setattr(monitor.time, "sleep", lambda _: None)
    real = discord.request_json
    monkeypatch.setattr(discord, "request_json", lambda m, u, *a, **k: real(m, u.replace("https://discord.com", s.url), *a, **k))
    monkeypatch.setenv("APIFY_TOKEN", "secret")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", HOOK)
    yield s
    s.http.shutdown()


START, RUN, ITEMS, POST = ("POST /acts/xerneas_ftw~vinted/runs", "GET /actor-runs/R", "GET /datasets/D/items",
                           "POST /api/webhooks/123/abc-DEF_1")


def finished(status="SUCCEEDED", message=None):
    return {"data": {"id": "R", "status": status, "statusMessage": message, "finishedAt": "x", "defaultDatasetId": "D"}}


def ready(srv, items, **kw):
    srv.answers[START] = [(201, {"data": {"id": "R", "status": "READY"}})]
    srv.answers[RUN] = [(200, {"data": {"id": "R", "status": "RUNNING"}}), (200, finished(**kw))]
    srv.answers[ITEMS] = [(200, items)]
    srv.answers[POST] = [(204, None)]


def test_check_waits_and_returns_the_changes(srv):
    ready(srv, [listing(1)])
    assert Monitor("secret", terms=["nike"], country="de", price_to=40).check() == [listing(1)]
    _, path, body, headers = srv.seen[0]
    assert body == {"searchTerms": ["nike"], "country": "DE", "priceTo": 40, "onlyChanges": True}
    assert "maxTotalChargeUsd=0.1" in path and headers["Authorization"] == "Bearer secret"
    assert "secret" not in path


def test_large_results_are_read_page_by_page(srv, monkeypatch):
    monkeypatch.setattr(monitor, "PAGE", 2)
    ready(srv, None)
    srv.answers[ITEMS] = [(200, [listing(1), listing(2)]), (200, [listing(3)])]
    assert [i["id"] for i in Monitor("t", terms=["a"]).check()] == ["1", "2", "3"]


def test_a_passing_error_while_waiting_is_retried(srv):
    ready(srv, [listing(1)])
    srv.answers[RUN].insert(0, (502, {"error": "x"}))
    assert len(Monitor("t", terms=["a"]).check()) == 1


def test_starting_a_run_is_never_repeated(srv):
    ready(srv, [])
    srv.answers[START] = [(500, {"error": "x"})]
    with pytest.raises(ApifyError) as err:
        Monitor("t", terms=["a"]).check()
    assert srv.count("POST /acts") == 1 and not err.value.fatal


def test_failed_run_raises_but_keeps_saved_rows(srv):
    ready(srv, [], status="FAILED", message="blocked")
    with pytest.raises(ApifyError, match="FAILED: blocked"):
        Monitor("t", terms=["a"]).check()
    ready(srv, [listing(1)], status="TIMED-OUT")
    assert len(Monitor("t", terms=["a"]).check()) == 1


@pytest.mark.parametrize("kw", [{"token": ""}, {"token": "t"}])
def test_missing_settings_are_refused(kw):
    with pytest.raises(ValueError):
        Monitor(**kw)


def test_a_single_string_is_refused():
    with pytest.raises(TypeError):
        Monitor("t", terms="nike")


def test_discord_sends_ten_per_message_without_mentions(srv):
    srv.answers[POST] = [(204, None)]
    send_discord(HOOK, [listing(n, title="@everyone") for n in range(23)])
    bodies = [b for *_, b, _h in srv.seen]
    assert [len(b["embeds"]) for b in bodies] == [10, 10, 3]
    assert all(b["allowed_mentions"] == {"parse": []} for b in bodies)


def test_price_drop_shows_both_prices():
    e = discord.embed(listing(1, "price_reduced", previousPrice=20))
    assert e["title"] == "Price drop: Item 1"
    assert e["fields"][0]["value"] == "~~20.00 EUR~~ 10.00 EUR\n11.20 EUR with buyer protection"
    assert [f["name"] for f in e["fields"]] == ["Price", "Brand"]


def test_listing_with_missing_fields_still_makes_an_embed():
    assert discord.embed({"title": None, "price": None})["title"] == "Vinted listing"


def test_discord_rate_limit_is_waited_out(srv, monkeypatch):
    waits = []
    monkeypatch.setattr(discord.time, "sleep", waits.append)
    srv.answers[POST] = [(429, {"retry_after": 1.5}), (204, None)]
    send_discord(HOOK, [listing(1)])
    assert waits == [2.0]


def test_discord_error_says_what_was_not_sent(srv):
    srv.answers[POST] = [(204, None), (404, {"message": "Unknown Webhook"})]
    with pytest.raises(DiscordError) as err:
        send_discord(HOOK, [listing(n) for n in range(12)])
    assert [i["id"] for i in err.value.undelivered] == ["10", "11"]
    assert "abc-DEF_1" not in str(err.value)


def test_other_urls_are_not_accepted_as_webhook():
    for bad in (None, "", "https://evil.test/api/webhooks/1/a", HOOK + "@evil.test"):
        with pytest.raises(ValueError):
            send_discord(bad, [listing(1)])


def test_cli_posts_new_and_cheaper_only(srv):
    ready(srv, [listing(1), listing(2, "price_reduced", previousPrice=20), listing(3, "price_increased", previousPrice=5)])
    assert cli.main(["--term", "nike"]) == 0
    assert len(srv.seen[-1][2]["embeds"]) == 2
    ready(srv, [listing(1), listing(2, "price_reduced", previousPrice=20)])
    assert cli.main(["--term", "nike", "--no-price-drops"]) == 0
    assert len(srv.seen[-1][2]["embeds"]) == 1


def test_cli_keeps_listings_while_discord_is_down(srv, monkeypatch):
    ready(srv, None)
    srv.answers[ITEMS] = [(200, [listing(1)]), (200, [listing(2)])]
    srv.answers[POST] = [(404, {})] + [(204, None)]
    rounds = []

    def sleep(_):
        rounds.append(1)
        if len(rounds) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", lambda s: sleep(s) if s > 60 else None)
    with pytest.raises(KeyboardInterrupt):
        srv.answers[RUN] = [(200, finished())]
        cli.main(["--term", "nike", "--every", "10"])
    posts = [b for k, _, b, _h in srv.seen if k == POST]
    assert [e["title"] for e in posts[1]["embeds"]] == ["Item 1", "Item 2"]


def test_cli_stops_on_a_bad_token(srv):
    ready(srv, [])
    srv.answers[START] = [(401, {"error": "bad token"})]
    assert cli.main(["--term", "nike", "--every", "10"]) == 1


def test_cli_prints_without_webhook(srv, monkeypatch, capsys):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL")
    ready(srv, [listing(1)])
    assert cli.main(["--term", "nike"]) == 0
    assert "NEW  10 EUR  Item 1  https://www.vinted.fr/items/1" in capsys.readouterr().out
