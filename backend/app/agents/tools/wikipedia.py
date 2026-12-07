from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, ToolRegistry

WIKIPEDIA_HOST = "en.wikipedia.org"
WIKIPEDIA_ORIGIN = f"https://{WIKIPEDIA_HOST}"
SEARCH_PATH = "/w/rest.php/v1/search/page"
SUMMARY_PATH = "/api/rest_v1/page/summary/"
ARTICLE_PATH = "/wiki/"
USER_AGENT_PRODUCT = "GenWorksBot/1.0"
MAX_CONTACT_CHARACTERS = 200
MAX_QUERY_CHARACTERS = 100
MAX_EXTRACT_CHARACTERS = 1200
MAX_REDIRECTS = 2
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
NOT_FOUND = 404

WIKIPEDIA_DESCRIPTION = (
    "Looks up a topic, person, place or event on English Wikipedia and returns the article title, a short "
    "summary and the page link. "
    "Use it for factual questions about well-known people, places, events or concepts where a cited source helps. "
    "Do not use it for the user's own files, for calculations, for opinions or creative writing, or for very "
    "recent news."
)
WIKIPEDIA_EXAMPLES = (
    "who was Alan Turing",
    "what is the Great Barrier Reef",
    "tell me about the history of the printing press",
)


class WikipediaInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARACTERS, description="The topic to look up")


def require_wikipedia_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != WIKIPEDIA_HOST or parts.port not in (None, 443):
        raise ToolError(f"only {WIKIPEDIA_ORIGIN} may be contacted")
    return url


def article_url(key: str) -> str:
    return f"{WIKIPEDIA_ORIGIN}{ARTICLE_PATH}{quote(key.replace(' ', '_'), safe='')}"


def user_agent(contact: str) -> str:
    clean = " ".join(contact.split())[:MAX_CONTACT_CHARACTERS]
    return f"{USER_AGENT_PRODUCT} ({clean})"


def trimmed_extract(text: str) -> str:
    clean = " ".join(text.split())
    if len(clean) <= MAX_EXTRACT_CHARACTERS:
        return clean
    return clean[:MAX_EXTRACT_CHARACTERS].rsplit(" ", 1)[0] + "…"


class WikipediaClient:
    def __init__(
        self, timeout_seconds: float, contact: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._client = httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": user_agent(contact), "Accept": "application/json"},
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_json(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any] | None:
        current = require_wikipedia_url(url)
        for _ in range(MAX_REDIRECTS + 1):
            response = await self.fetch(current, params)
            if response.status_code not in REDIRECT_STATUSES:
                return self.read_json(response)
            current = require_wikipedia_url(urljoin(current, response.headers.get("location", "")))
            params = None
        raise ToolError("Wikipedia redirected too many times")

    async def fetch(self, url: str, params: dict[str, str] | None) -> httpx.Response:
        try:
            return await self._client.get(url, params=params)
        except httpx.TimeoutException as error:
            raise ToolError("Wikipedia did not answer in time") from error
        except httpx.HTTPError as error:
            raise ToolError(f"Wikipedia could not be reached: {type(error).__name__}") from error

    def read_json(self, response: httpx.Response) -> dict[str, Any] | None:
        if response.status_code == NOT_FOUND:
            return None
        if response.status_code >= 400:
            raise ToolError(f"Wikipedia answered with status {response.status_code}")
        payload = response.json()
        return payload if isinstance(payload, dict) else None

    async def search_key(self, query: str) -> str | None:
        payload = await self.get_json(f"{WIKIPEDIA_ORIGIN}{SEARCH_PATH}", {"q": query, "limit": "1"})
        pages = (payload or {}).get("pages") or []
        first = pages[0] if pages and isinstance(pages[0], dict) else {}
        key = first.get("key")
        return key if isinstance(key, str) and key else None

    async def summary(self, key: str) -> dict[str, Any] | None:
        return await self.get_json(f"{WIKIPEDIA_ORIGIN}{SUMMARY_PATH}{quote(key, safe='')}")

    async def lookup(self, query: str) -> ToolOutput:
        key = await self.search_key(query)
        summary = None if key is None else await self.summary(key)
        if key is None or not summary or not summary.get("extract"):
            return {"found": False, "query": query, "message": f"Wikipedia has no article matching {query}"}
        title = str(summary.get("title") or key.replace("_", " "))
        return {"found": True, "title": title, "extract": trimmed_extract(str(summary["extract"])), "url": article_url(key)}


def register_wikipedia(registry: ToolRegistry, client: WikipediaClient) -> None:
    async def wikipedia_lookup(args: WikipediaInput, context: ToolContext) -> ToolOutput:
        return await client.lookup(args.query)

    registry.register(
        "wikipedia_lookup", WIKIPEDIA_DESCRIPTION, WikipediaInput, wikipedia_lookup, examples=WIKIPEDIA_EXAMPLES
    )
