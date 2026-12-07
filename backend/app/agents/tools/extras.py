from pydantic import ValidationError

from app.agents.tools.registry import ToolOutput, ToolResult
from app.schemas.threads import ChartResult, ToolResultExtra, WebLink

CHART_TYPE = "chart"
SECURE_SCHEME = "https://"


def chart_from(output: ToolOutput) -> ChartResult | None:
    if output.get("type") != CHART_TYPE:
        return None
    try:
        return ChartResult.model_validate(output)
    except ValidationError:
        return None


def links_from(output: ToolOutput) -> list[WebLink]:
    title, url = output.get("title"), output.get("url")
    if isinstance(title, str) and isinstance(url, str) and url.startswith(SECURE_SCHEME):
        return [WebLink(title=title, url=url)]
    return []


def tool_extra(result: ToolResult) -> ToolResultExtra | None:
    if not result.succeeded or result.output is None:
        return None
    chart = chart_from(result.output)
    links = links_from(result.output)
    if chart is None and not links:
        return None
    return ToolResultExtra(tool=result.tool, chart=chart, links=links)
