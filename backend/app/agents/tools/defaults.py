from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx
import structlog

from app.agents.tools.calculator import register_calculator
from app.agents.tools.charts import register_make_chart
from app.agents.tools.documents import register_list_documents
from app.agents.tools.github import connect_github
from app.agents.tools.registry import ToolRegistry
from app.agents.tools.wikipedia import WikipediaClient, register_wikipedia
from app.core.config import Settings
from app.schemas.integrations import IntegrationState, IntegrationStatus

Closer = Callable[[], Awaitable[None]]
WIKIPEDIA_INTEGRATION = "wikipedia"
WIKIPEDIA_LABEL = "Wikipedia"
MISSING_CONTACT = (
    "WIKIPEDIA_CONTACT is not set. Wikipedia refuses requests that carry no contact URL or email in the "
    "User-Agent, so the lookup tool is not registered"
)

logger = structlog.get_logger(__name__)


@dataclass
class ToolServices:
    registry: ToolRegistry
    integrations: list[IntegrationStatus] = field(default_factory=list)
    closers: list[Closer] = field(default_factory=list)

    async def aclose(self) -> None:
        for closer in reversed(self.closers):
            try:
                await closer()
            except Exception:
                logger.exception("tool_service_close_failed")
        self.closers.clear()


def build_local_registry(settings: Settings) -> ToolRegistry:
    registry = ToolRegistry(
        timeout_seconds=settings.tool_timeout_seconds,
        max_output_characters=settings.tool_output_max_characters,
    )
    register_calculator(registry)
    register_list_documents(registry)
    register_make_chart(registry)
    return registry


def wikipedia_status(state: IntegrationState, detail: str | None, tools: list[str] | None = None) -> IntegrationStatus:
    return IntegrationStatus(
        name=WIKIPEDIA_INTEGRATION, label=WIKIPEDIA_LABEL, state=state, detail=detail, tools=tools or []
    )


def start_wikipedia(
    settings: Settings, services: ToolServices, transport: httpx.AsyncBaseTransport | None
) -> IntegrationStatus:
    if not settings.wikipedia_enabled:
        return wikipedia_status("disabled", "WIKIPEDIA_ENABLED is off")
    if not settings.wikipedia_contact.strip():
        logger.warning("wikipedia_not_registered", reason=MISSING_CONTACT)
        return wikipedia_status("failed", MISSING_CONTACT)
    client = WikipediaClient(settings.tool_timeout_seconds, settings.wikipedia_contact, transport)
    register_wikipedia(services.registry, client)
    services.closers.append(client.aclose)
    return wikipedia_status("connected", None, ["wikipedia_lookup"])


async def start_tool_services(
    settings: Settings, wikipedia_transport: httpx.AsyncBaseTransport | None = None
) -> ToolServices:
    services = ToolServices(build_local_registry(settings))
    services.integrations.append(start_wikipedia(settings, services, wikipedia_transport))
    github = await connect_github(settings, services.registry)
    services.integrations.append(github.status)
    if github.connection is not None:
        services.closers.append(github.connection.aclose)
    return services
