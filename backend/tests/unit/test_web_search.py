"""The search provider client. The only server contacted is one on the loopback interface."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.research.web_search import (
    MAX_RESULTS,
    BraveSearch,
    SearchError,
    SearchNotConfigured,
    build_search,
    clean_query,
    parse_brave,
)

NOT_A_KEY = "test-token-not-a-key"


def test_results_are_read_as_plain_text():
    payload = {
        "web": {
            "results": [
                {
                    "title": "Fire ruled <strong>accidental</strong>",
                    "url": "https://courier.example.test/a",
                    "description": "The <strong>marshal</strong>\n said  so.",
                },
                {"title": "No address"},
                "not a result",
                {"url": "https://forum.example.test/b"},
            ]
        }
    }

    results = parse_brave(payload)

    assert [(r.title, r.url, r.snippet) for r in results] == [
        ("Fire ruled accidental", "https://courier.example.test/a", "The marshal said so."),
        ("", "https://forum.example.test/b", ""),
    ]


@pytest.mark.parametrize("payload", [{}, {"web": None}, {"web": {"results": None}}, {"web": []}])
def test_an_unexpected_answer_gives_no_results(payload):
    assert parse_brave(payload) == []


def test_the_number_of_results_is_capped():
    rows = [{"url": f"https://a.example.test/{n}", "title": "t"} for n in range(30)]

    assert len(parse_brave({"web": {"results": rows}})) == MAX_RESULTS


def test_queries_are_one_short_line():
    assert clean_query("  Odalys\tBrennick\r\nfire \x00 ") == "Odalys Brennick fire"
    assert len(clean_query("word " * 100)) <= 200


def test_keys_do_not_show_when_settings_are_printed():
    settings = get_settings().model_copy(
        update={"search_api_key": SecretStr(NOT_A_KEY), "anthropic_api_key": SecretStr(NOT_A_KEY)}
    )

    assert NOT_A_KEY not in repr(settings) and NOT_A_KEY not in str(settings.model_dump())


def test_an_empty_key_counts_as_no_key():
    with pytest.raises(SearchNotConfigured, match="SEARCH_API_KEY"):
        build_search(get_settings().model_copy(update={"search_api_key": SecretStr("")}))


def test_web_research_needs_a_key_and_a_known_provider():
    settings = get_settings()

    with pytest.raises(SearchNotConfigured, match="SEARCH_API_KEY"):
        build_search(settings.model_copy(update={"search_api_key": None}))
    with pytest.raises(SearchNotConfigured, match="SEARCH_PROVIDER"):
        build_search(
            settings.model_copy(
                update={"search_provider": "nope", "search_api_key": SecretStr("k")}
            )
        )
    assert (
        build_search(settings.model_copy(update={"search_api_key": SecretStr(NOT_A_KEY)})).name
        == "brave"
    )


class _Handler(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict[str, str]]] = []
    status = 200

    def do_GET(self):
        type(self).seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
        body = json.dumps(
            {"web": {"results": [{"title": "T", "url": "https://a.example.test/1"}]}}
            if self.status == 200
            else {"error": {"detail": f"bad token {NOT_A_KEY}"}}
        ).encode()
        self.send_response(self.status)
        if self.status in (301, 302, 307, 308):
            self.send_header("Location", "/elsewhere")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def endpoint():
    _Handler.seen, _Handler.status = [], 200
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/res/v1/web/search"
    server.shutdown()
    server.server_close()


def test_the_request_sends_the_query_and_the_key_in_a_header(endpoint):
    results = BraveSearch(NOT_A_KEY, endpoint).search("Odalys Brennick fire")

    path, headers = _Handler.seen[0]
    query = parse_qs(urlsplit(path).query)
    assert [r.url for r in results] == ["https://a.example.test/1"]
    assert query["q"] == ["Odalys Brennick fire"] and query["count"] == [str(MAX_RESULTS)]
    assert headers["x-subscription-token"] == NOT_A_KEY and NOT_A_KEY not in path
    assert headers["accept"] == "application/json"


@pytest.mark.parametrize("status", [401, 429, 500])
def test_a_refusal_by_the_service_is_reported_without_its_body(endpoint, status):
    _Handler.status = status

    with pytest.raises(SearchError) as error:
        BraveSearch(NOT_A_KEY, endpoint).search("anything")

    assert str(error.value) == f"The search service answered with status {status}."


def test_a_service_that_is_down_is_reported():
    with pytest.raises(SearchError, match="could not be reached"):
        BraveSearch(NOT_A_KEY, "http://127.0.0.1:1/search").search("anything")


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_a_redirect_is_not_followed_because_the_key_would_travel_with_it(endpoint, status):
    _Handler.status = status

    with pytest.raises(SearchError, match=f"status {status}"):
        BraveSearch(NOT_A_KEY, endpoint).search("anything")

    assert [path.split("?")[0] for path, _ in _Handler.seen] == ["/res/v1/web/search"]
