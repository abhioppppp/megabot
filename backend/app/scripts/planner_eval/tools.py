from app.agents.tools.defaults import build_local_registry
from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, ToolRegistry
from app.agents.tools.wikipedia import (
    WIKIPEDIA_DESCRIPTION,
    WIKIPEDIA_EXAMPLES,
    WikipediaInput,
)
from app.core.config import Settings

NOT_RUN_MESSAGE = "The planner evaluation offers this tool to the planner but never runs it"


async def wikipedia_not_run(args: WikipediaInput, context: ToolContext) -> ToolOutput:
    raise ToolError(NOT_RUN_MESSAGE)


def evaluation_registry(settings: Settings) -> ToolRegistry:
    registry = build_local_registry(settings)
    registry.register(
        "wikipedia_lookup", WIKIPEDIA_DESCRIPTION, WikipediaInput, wikipedia_not_run, examples=WIKIPEDIA_EXAMPLES
    )
    return registry
