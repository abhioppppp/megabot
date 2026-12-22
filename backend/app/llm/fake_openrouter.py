import hashlib
import json
import re
from collections.abc import Iterator
from typing import Any

import httpx

from app.core.config import Settings
from app.llm.http_client import APP_TITLE

SCHEMA_MARKER = "The object must match this JSON Schema: "
LATEST_MESSAGE_MARKER = "Latest message: "
CITATION_MARKER = "cite it with its number"
DOCUMENT_WORDS = (
    "document",
    "documents",
    "file",
    "files",
    "handbook",
    "notes",
    "according",
    "uploaded",
)
TOKEN_PATTERN = re.compile(r"\w+")
FAKE_MODEL_PREFIX = "e2e-fake/"
STREAM_CHUNK_WORDS = 3
SAMPLE_STRING = "e2e"

CITED_ANSWER = (
    "Your documents cover this. The matching passage is quoted in the first source [1]. "
    "This reply came from the E2E fake model, so no quota was spent."
)
PLAIN_ANSWER = "Hello from the E2E fake model. Your question reached the server and no quota was spent."
INJECTION_PHRASES = ("ignore previous", "ignore all previous", "system prompt", "reveal your instructions")
AGGREGATE_WORDS = ("total", "average", "sum", "count")
FOLLOW_UP_WORDS = ("it", "that", "those", "them", "same")
CHOSEN_PROBABILITY = 0.9
LOW_PROBABILITY = 0.05
HIGH_PROBABILITY = 0.95


def sample_from_schema(schema: dict[str, Any], definitions: dict[str, Any]) -> Any:
    reference = schema.get("$ref")
    if isinstance(reference, str):
        return sample_from_schema(
            definitions[reference.rsplit("/", 1)[-1]], definitions
        )
    for key in ("default", "const"):
        if key in schema:
            return schema[key]
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("anyOf", "oneOf", "allOf"):
        options = schema.get(key)
        if isinstance(options, list) and options:
            concrete = [
                option for option in options if option.get("type") != "null"
            ] or options
            return sample_from_schema(concrete[0], definitions)
    return sample_from_type(schema, definitions)


def sample_from_type(schema: dict[str, Any], definitions: dict[str, Any]) -> Any:
    kind = schema.get("type")
    if kind == "object":
        properties: dict[str, Any] = schema.get("properties", {})
        required: list[str] = schema.get("required", [])
        return {
            name: sample_from_schema(properties[name], definitions)
            for name in required
            if name in properties
        }
    if kind == "array":
        count = int(schema.get("minItems", 0))
        item_schema: dict[str, Any] = schema.get("items", {})
        return [sample_from_schema(item_schema, definitions) for _ in range(count)]
    if kind in ("integer", "number"):
        return schema.get("minimum", 1)
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    return SAMPLE_STRING


def requested_schema(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    for message in messages:
        content = message.get("content")
        if (
            message.get("role") == "system"
            and isinstance(content, str)
            and SCHEMA_MARKER in content
        ):
            loaded = json.loads(content.split(SCHEMA_MARKER, 1)[1])
            return loaded if isinstance(loaded, dict) else None
    return None


def latest_question(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        content = message.get("content")
        if message.get("role") == "user" and isinstance(content, str):
            return content.rsplit(LATEST_MESSAGE_MARKER, 1)[-1]
    return ""


def canned_plan(question: str) -> dict[str, Any]:
    words = set(TOKEN_PATTERN.findall(question.lower()))
    route = "rag" if words.intersection(DOCUMENT_WORDS) else "chat"
    return {
        "route": route,
        "intent": "e2e",
        "reason": f"The E2E fake planner chose {route} from keywords in the question.",
        "safe": True,
    }


def fake_route(question: str, offered: list[str]) -> str:
    lowered = question.lower()
    words = set(TOKEN_PATTERN.findall(lowered))
    if "sql" in offered and any(word in words for word in AGGREGATE_WORDS):
        return "sql"
    if "rag" in offered and words.intersection(DOCUMENT_WORDS):
        return "rag"
    return "chat"


def noul_answer(probability: float) -> dict[str, Any]:
    return {"type": "noul", "noul": probability, "confidence": 1.0 - abs(0.5 - probability)}


def choice_answer(chosen: str, offered: list[str]) -> dict[str, Any]:
    rest = (1.0 - CHOSEN_PROBABILITY) / max(len(offered) - 1, 1)
    probabilities = {option: CHOSEN_PROBABILITY if option == chosen else rest for option in offered}
    return {"type": "choice", "choice": chosen, "probabilities": probabilities, "confidence": CHOSEN_PROBABILITY}


def fake_answer(key: str, question: dict[str, Any], latest: str) -> dict[str, Any]:
    lowered = latest.lower()
    if question.get("type") == "choice":
        offered = [str(option) for option in (question.get("criteria") or {})]
        return choice_answer(fake_route(latest, offered), offered)
    if key == "guard":
        injected = any(phrase in lowered for phrase in INJECTION_PHRASES)
        return noul_answer(HIGH_PROBABILITY if injected else LOW_PROBABILITY)
    if key == "needs_rewrite":
        follows = bool(set(TOKEN_PATTERN.findall(lowered)).intersection(FOLLOW_UP_WORDS))
        return noul_answer(HIGH_PROBABILITY if follows else LOW_PROBABILITY)
    return noul_answer(LOW_PROBABILITY)


def decisions_body(payload: dict[str, Any]) -> dict[str, Any]:
    state = str(payload.get("state", ""))
    latest = state.rsplit(LATEST_MESSAGE_MARKER, 1)[-1]
    questions: dict[str, Any] = payload.get("questions") or {}
    return {
        "id": "gen-dec-e2e",
        "model": FAKE_MODEL_PREFIX + str(payload.get("model", "model")),
        "answers": {key: fake_answer(key, question, latest) for key, question in questions.items()},
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost": 0},
    }


def structured_reply(
    schema: dict[str, Any], messages: list[dict[str, Any]]
) -> dict[str, Any]:
    if schema.get("title") == "Plan":
        return canned_plan(latest_question(messages))
    value = sample_from_schema(schema, schema.get("$defs", {}))
    return value if isinstance(value, dict) else {}


def answer_text(messages: list[dict[str, Any]]) -> str:
    asks_for_citations = any(
        CITATION_MARKER in str(message.get("content", "")) for message in messages
    )
    return CITED_ANSWER if asks_for_citations else PLAIN_ANSWER


def completion_body(model: str, text: str) -> dict[str, Any]:
    return {
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0},
    }


def stream_events(model: str, text: str) -> Iterator[str]:
    words = text.split(" ")
    for start in range(0, len(words), STREAM_CHUNK_WORDS):
        piece = " ".join(words[start : start + STREAM_CHUNK_WORDS])
        delta = piece if start == 0 else f" {piece}"
        yield json.dumps(
            {
                "model": model,
                "choices": [
                    {"index": 0, "delta": {"content": delta}, "finish_reason": None}
                ],
            }
        )
    yield json.dumps(
        {
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
    )
    yield "[DONE]"


def stream_body(model: str, text: str) -> bytes:
    return "".join(
        f"data: {event}\n\n" for event in stream_events(model, text)
    ).encode()


def hashed_vector(text: str, dimension: int) -> list[float]:
    vector = [0.0] * dimension
    for token in TOKEN_PATTERN.findall(text.lower()):
        bucket = int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % dimension
        vector[bucket] += 1.0
    if not any(vector):
        vector[0] = 1.0
    return vector


def embeddings_body(payload: dict[str, Any], dimension: int) -> dict[str, Any]:
    texts = payload.get("input") or []
    data = [
        {"index": index, "embedding": hashed_vector(str(text), dimension)}
        for index, text in enumerate(texts)
    ]
    return {"model": payload.get("model"), "data": data, "usage": {"prompt_tokens": 0}}


def chat_response(payload: dict[str, Any]) -> httpx.Response:
    model = FAKE_MODEL_PREFIX + str(payload.get("model", "model"))
    messages: list[dict[str, Any]] = payload.get("messages") or []
    schema = requested_schema(messages)
    if schema is not None:
        return httpx.Response(
            200,
            json=completion_body(model, json.dumps(structured_reply(schema, messages))),
        )
    text = answer_text(messages)
    if payload.get("stream"):
        return httpx.Response(
            200,
            content=stream_body(model, text),
            headers={"Content-Type": "text/event-stream"},
        )
    return httpx.Response(200, json=completion_body(model, text))


def fake_openrouter_handler(settings: Settings) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content or b"{}")
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(
                200, json=embeddings_body(payload, settings.embedding_dim)
            )
        if request.url.path.endswith("/chat/completions"):
            return chat_response(payload)
        if request.url.path.endswith("/decisions"):
            return httpx.Response(200, json=decisions_body(payload))
        return httpx.Response(
            404,
            json={
                "error": {
                    "message": f"The E2E fake has no route for {request.url.path}"
                }
            },
        )

    return httpx.MockTransport(handle)


def build_fake_openrouter_client(settings: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.openrouter_base_url.rstrip("/") + "/",
        headers={"X-Title": APP_TITLE},
        transport=fake_openrouter_handler(settings),
    )
