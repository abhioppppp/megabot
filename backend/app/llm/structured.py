import json
import re

from pydantic import BaseModel, ValidationError

from app.llm.types import ChatMessage

CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
MAX_ERROR_FEEDBACK_LENGTH = 1500


class InvalidStructuredOutput(Exception):
    pass


def schema_instruction(schema: type[BaseModel]) -> ChatMessage:
    schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
    return {
        "role": "system",
        "content": (
            "Reply with a single JSON object and nothing else: no prose, no markdown, "
            f"no code fences. The object must match this JSON Schema: {schema_json}"
        ),
    }


def extract_json_text(raw_text: str) -> str:
    stripped = raw_text.strip()
    fenced = CODE_FENCE_PATTERN.match(stripped)
    if fenced:
        stripped = fenced.group(1).strip()
    if stripped.startswith("{"):
        return stripped
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end <= start:
        raise InvalidStructuredOutput("The reply contains no JSON object")
    return stripped[start : end + 1]


def parse_structured_output[SchemaType: BaseModel](
    schema: type[SchemaType], raw_text: str
) -> SchemaType:
    try:
        return schema.model_validate_json(extract_json_text(raw_text))
    except ValidationError as error:
        raise InvalidStructuredOutput(str(error)[:MAX_ERROR_FEEDBACK_LENGTH]) from error


def repair_messages(
    messages: list[ChatMessage], raw_text: str, problem: str
) -> list[ChatMessage]:
    return [
        *messages,
        {"role": "assistant", "content": raw_text},
        {
            "role": "user",
            "content": (
                f"That reply was not valid. Problem: {problem}\n"
                "Reply again with only the corrected JSON object."
            ),
        },
    ]
