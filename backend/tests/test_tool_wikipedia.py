from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from app.agents.tools.defaults import start_tool_services
from app.agents.tools.extras import tool_extra
from app.agents.tools.registry import ToolContext, ToolError, ToolRegistry
from app.agents.tools.wikipedia import (
    WikipediaClient,
    register_wikipedia,
    require_wikipedia_url,
)
from tests.conftest import build_test_settings

SEARCH_PATH = "/w/rest.php/v1/search/page"
SUMMARY_PATH = "/api/rest_v1/page/summary/Alan_Turing"
TURING_EXTRACT = "Alan Mathison Turing was an English mathematician, computer scientist and cryptanalyst."

Handler = Callable[[httpx.Request], httpx.Response]


def turing_handler(requests: list[httpx.Request]) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == SEARCH_PATH:
            return httpx.Response(200, json={"pages": [{"key": "Alan_Turing", "title": "Alan Turing"}]})
        if request.url.path == SUMMARY_PATH:
            return httpx.Response(200, json={"title": "Alan Turing", "extract": TURING_EXTRACT})
        return httpx.Response(404)

    return handle


def client_with(handler: Handler) -> WikipediaClient:
    return WikipediaClient(timeout_seconds=2.0, contact="https://example.org/contact", transport=httpx.MockTransport(handler))


async def run_lookup(tmp_path: Path, handler: Handler, query: str = "Alan Turing") -> dict[str, Any]:
    client = client_with(handler)
    registry = ToolRegistry()
    register_wikipedia(registry, client)
    context = ToolContext(user_id="user-a", session_factory=cast(Any, None), settings=build_test_settings(tmp_path))
    try:
        result = await registry.run("wikipedia_lookup", {"query": query}, context)
    finally:
        await client.aclose()
    state = result.as_state()
    extra = tool_extra(result)
    state["links"] = [] if extra is None else [link.model_dump() for link in extra.links]
    return state


async def test_lookup_returns_title_extract_and_link(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    state = await run_lookup(tmp_path, turing_handler(requests))

    assert state["output"] == {
        "found": True,
        "title": "Alan Turing",
        "extract": TURING_EXTRACT,
        "url": "https://en.wikipedia.org/wiki/Alan_Turing",
    }
    assert state["links"] == [{"title": "Alan Turing", "url": "https://en.wikipedia.org/wiki/Alan_Turing"}]
    assert {request.url.host for request in requests} == {"en.wikipedia.org"}
    assert requests[0].url.params["q"] == "Alan Turing"
    assert requests[0].headers["user-agent"] == "GenWorksBot/1.0 (https://example.org/contact)"


async def test_lookup_caps_a_long_extract(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == SEARCH_PATH:
            return httpx.Response(200, json={"pages": [{"key": "Alan_Turing"}]})
        return httpx.Response(200, json={"title": "Alan Turing", "extract": "word " * 2000})

    state = await run_lookup(tmp_path, handle)

    assert len(state["output"]["extract"]) <= 1201


async def test_lookup_says_when_nothing_is_found(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"pages": []})

    state = await run_lookup(tmp_path, handle, query="qwzxv nonsense")

    assert state["output"] == {
        "found": False,
        "query": "qwzxv nonsense",
        "message": "Wikipedia has no article matching qwzxv nonsense",
    }
    assert state["links"] == []


async def test_a_redirect_to_another_host_is_refused(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == SEARCH_PATH:
            return httpx.Response(200, json={"pages": [{"key": "Alan_Turing"}]})
        return httpx.Response(302, headers={"location": "https://evil.example/steal"})

    state = await run_lookup(tmp_path, handle)

    assert state["error"] == "only https://en.wikipedia.org may be contacted"


async def test_a_redirect_within_wikipedia_is_followed(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == SEARCH_PATH:
            return httpx.Response(200, json={"pages": [{"key": "Turing"}]})
        if request.url.path.endswith("/Turing"):
            return httpx.Response(302, headers={"location": "Alan_Turing"})
        return httpx.Response(200, json={"title": "Alan Turing", "extract": TURING_EXTRACT})

    state = await run_lookup(tmp_path, handle)

    assert state["output"]["extract"] == TURING_EXTRACT


async def test_a_timeout_becomes_a_clear_error(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    state = await run_lookup(tmp_path, handle)

    assert state["error"] == "Wikipedia did not answer in time"


async def test_a_server_error_becomes_a_clear_error(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    state = await run_lookup(tmp_path, handle)

    assert state["error"] == "Wikipedia answered with status 503"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/wiki/Alan_Turing",
        "http://en.wikipedia.org/wiki/Alan_Turing",
        "https://en.wikipedia.org.evil.example/wiki/x",
        "https://de.wikipedia.org/wiki/Alan_Turing",
        "https://en.wikipedia.org:8443/wiki/x",
    ],
)
def test_other_hosts_are_rejected(url: str) -> None:
    with pytest.raises(ToolError):
        require_wikipedia_url(url)


async def test_over_long_queries_are_rejected(tmp_path: Path) -> None:
    state = await run_lookup(tmp_path, turing_handler([]), query="x" * 101)

    assert "100 characters" in state["error"]


@pytest.mark.parametrize(
    ("overrides", "state", "registered"),
    [
        ({"wikipedia_contact": "https://example.org/contact"}, "connected", True),
        ({"wikipedia_contact": ""}, "failed", False),
        ({"wikipedia_enabled": False, "wikipedia_contact": "https://example.org/contact"}, "disabled", False),
    ],
)
async def test_the_lookup_is_registered_only_with_a_contact(
    overrides: dict[str, Any], state: str, registered: bool, tmp_path: Path
) -> None:
    services = await start_tool_services(build_test_settings(tmp_path, **overrides))
    try:
        wikipedia = services.integrations[0]
        assert wikipedia.name == "wikipedia"
        assert wikipedia.state == state
        assert ("wikipedia_lookup" in services.registry.names()) is registered
        if state == "failed":
            assert wikipedia.detail is not None and "WIKIPEDIA_CONTACT is not set" in wikipedia.detail
    finally:
        await services.aclose()
