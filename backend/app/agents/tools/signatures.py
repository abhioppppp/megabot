from typing import Any

from app.agents.tools.registry import ToolDescription

TYPE_WORDS = {"string": "text", "integer": "integer", "number": "number", "boolean": "true/false"}
UNKNOWN_TYPE = "value"


def without_null(schema: dict[str, Any]) -> dict[str, Any]:
    options = [option for option in schema.get("anyOf", []) if option.get("type") != "null"]
    return options[0] if len(options) == 1 else schema


def type_words(schema: dict[str, Any]) -> str:
    plain = without_null(schema)
    if "enum" in plain:
        return "|".join(str(value) for value in plain["enum"])
    if plain.get("type") == "array":
        return f"list of {type_words(plain.get('items', {}))}"
    return TYPE_WORDS.get(str(plain.get("type")), UNKNOWN_TYPE)


def argument_text(name: str, schema: dict[str, Any], required: bool) -> str:
    return f"{name}{'' if required else '?'}: {type_words(schema)}"


def tool_signature(tool: ToolDescription) -> str:
    schema = tool["input_schema"]
    required = set(schema.get("required", []))
    properties: dict[str, dict[str, Any]] = schema.get("properties", {})
    arguments = [argument_text(name, details, name in required) for name, details in properties.items()]
    return f"{tool['name']}({', '.join(arguments)})"
