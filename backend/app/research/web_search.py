"""Web search for the research agent. Off by default.

The design asks for "a search API of your choice" behind client-side tools. The provider
here is the Brave Search API; another one is a new class with the same `search` method and
a line in `build_search`. Only the query the model wrote leaves the system.

Search results are leads, never evidence: the agent can only record a fact from the stored
text of a page it has fetched.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from app.config import Settings

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
MAX_RESULTS = 8
MAX_QUERY_CHARS = 200
MAX_TITLE_CHARS = 200
MAX_SNIPPET_CHARS = 400
SEARCH_TIMEOUT_SECONDS = 15.0
_TAG = re.compile(r"<[^>]{0,200}>")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


class SearchError(Exception):
    """The search could not be run. The message is shown to the model."""


class SearchNotConfigured(Exception):
    """Web research is switched on but cannot work as configured."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str) -> list[SearchResult]: ...


def clean_query(query: str) -> str:
    return " ".join(_CONTROL.sub(" ", query).split())[:MAX_QUERY_CHARS]


def _plain(value: Any, limit: int) -> str:
    """Result text as plain text: providers mark matches with tags such as <strong>."""
    return " ".join(_CONTROL.sub(" ", _TAG.sub("", str(value or ""))).split())[:limit]


def parse_brave(payload: dict[str, Any]) -> list[SearchResult]:
    web = payload.get("web")
    rows = web.get("results") if isinstance(web, dict) else None
    results = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and isinstance(row.get("url"), str) and row["url"]:
            results.append(
                SearchResult(
                    title=_plain(row.get("title"), MAX_TITLE_CHARS),
                    url=row["url"],
                    snippet=_plain(row.get("description"), MAX_SNIPPET_CHARS),
                )
            )
    return results[:MAX_RESULTS]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key header to another address. It is an error instead."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class BraveSearch:
    name = "brave"

    def __init__(self, api_key: str, endpoint: str = BRAVE_ENDPOINT) -> None:
        self._api_key = api_key
        self._endpoint = endpoint

    def search(self, query: str) -> list[SearchResult]:
        params = urllib.parse.urlencode(
            {"q": query, "count": MAX_RESULTS, "text_decorations": "false"}
        )
        request = urllib.request.Request(  # noqa: S310 - fixed https endpoint
            f"{self._endpoint}?{params}",
            headers={"Accept": "application/json", "X-Subscription-Token": self._api_key},
        )
        try:
            with _OPENER.open(request, timeout=SEARCH_TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read(4 * 1024 * 1024))
        except urllib.error.HTTPError as exc:
            # The provider's body is not passed on: it can repeat the key or the query.
            raise SearchError(f"The search service answered with status {exc.code}.") from exc
        except (OSError, ValueError) as exc:
            raise SearchError("The search service could not be reached.") from exc
        return parse_brave(payload if isinstance(payload, dict) else {})


PROVIDERS = ("brave",)


def build_search(settings: Settings) -> SearchProvider:
    """The configured provider. Raises SearchNotConfigured with a message for the admin."""
    if settings.search_provider not in PROVIDERS:
        raise SearchNotConfigured(
            f"SEARCH_PROVIDER is '{settings.search_provider}'. Supported: {', '.join(PROVIDERS)}."
        )
    key = settings.search_api_key.get_secret_value() if settings.search_api_key else ""
    if not key:
        raise SearchNotConfigured(
            "Web research is on (RESEARCH_WEB_ENABLED) but SEARCH_API_KEY is not set."
        )
    return BraveSearch(key)
