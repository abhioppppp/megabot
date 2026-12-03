import json
from typing import Any

import httpx

from app.core.config import get_settings

FREE_SUFFIX = ":free"
REQUEST_TIMEOUT_SECONDS = 30.0


def fetch_models(client: httpx.Client, path: str) -> list[dict[str, Any]]:
    response = client.get(path)
    response.raise_for_status()
    data = response.json().get("data", [])
    return [model for model in data if isinstance(model, dict)]


def is_free(model: dict[str, Any]) -> bool:
    return str(model.get("id", "")).endswith(FREE_SUFFIX)


def supported_parameters(model: dict[str, Any]) -> set[str]:
    return set(model.get("supported_parameters") or [])


def supports_json_mode(model: dict[str, Any]) -> bool:
    return bool({"response_format", "structured_outputs"} & supported_parameters(model))


def supports_tools(model: dict[str, Any]) -> bool:
    return "tools" in supported_parameters(model)


def yes_no(value: bool) -> str:
    return "yes" if value else "no"


def print_chat_models(models: list[dict[str, Any]]) -> None:
    print(f"Free chat models ({len(models)})")
    print(f"  {'id':<55} {'context':>9}  {'json':<4}  tools")
    for model in models:
        print(
            f"  {model['id']:<55} {model.get('context_length') or '?':>9}  "
            f"{yes_no(supports_json_mode(model)):<4}  {yes_no(supports_tools(model))}"
        )


def print_embedding_models(models: list[dict[str, Any]]) -> None:
    print(f"\nFree embedding models ({len(models)})")
    for model in models:
        print(f"  {model['id']}")


def print_capabilities_line(models: list[dict[str, Any]]) -> None:
    capabilities = {
        model["id"]: {
            "supports_tools": supports_tools(model),
            "supports_json_mode": supports_json_mode(model),
        }
        for model in models
    }
    print("\nPaste into .env if you use these models:")
    print(f"MODEL_CAPABILITIES={json.dumps(capabilities, separators=(',', ':'))}")


def main() -> None:
    base_url = get_settings().openrouter_base_url.rstrip("/") + "/"
    with httpx.Client(base_url=base_url, timeout=REQUEST_TIMEOUT_SECONDS) as client:
        chat_models = sorted(
            (model for model in fetch_models(client, "models") if is_free(model)),
            key=lambda model: model["id"],
        )
        embedding_models = sorted(
            (model for model in fetch_models(client, "embeddings/models") if is_free(model)),
            key=lambda model: model["id"],
        )
    print_chat_models(chat_models)
    print_embedding_models(embedding_models)
    print_capabilities_line(chat_models)


if __name__ == "__main__":
    main()
