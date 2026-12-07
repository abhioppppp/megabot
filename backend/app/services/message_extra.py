from typing import Any

from app.schemas.threads import SqlResultExtra, ToolResultExtra

TURN_KIND = "turn"


def pack_extra(sql: SqlResultExtra | None, tool: ToolResultExtra | None) -> dict[str, Any] | None:
    if tool is None:
        return None if sql is None else sql.model_dump(mode="json")
    return {
        "kind": TURN_KIND,
        "sql": None if sql is None else sql.model_dump(mode="json"),
        "tool": tool.model_dump(mode="json"),
    }


def unpack_extra(stored: dict[str, Any] | None) -> tuple[SqlResultExtra | None, ToolResultExtra | None]:
    if not stored:
        return None, None
    if stored.get("kind") != TURN_KIND:
        return SqlResultExtra.model_validate(stored), None
    sql = stored.get("sql")
    tool = stored.get("tool")
    return (
        SqlResultExtra.model_validate(sql) if sql else None,
        ToolResultExtra.model_validate(tool) if tool else None,
    )
