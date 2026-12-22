from typing import Any

import httpx

from app.core.config import get_settings
from app.scripts.list_free_models import REQUEST_TIMEOUT_SECONDS, fetch_models, is_free

DECISION_MODELS_PATH = "models?output_modalities=decisions"
NO_CONTEXT = "?"


def free_decision_models(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((model for model in models if is_free(model)), key=lambda model: str(model["id"]))


def print_decision_models(models: list[dict[str, Any]]) -> None:
    print(f"Free decision models ({len(models)})")
    print(f"  {'id':<55} {'context':>9}")
    for model in models:
        print(f"  {model['id']:<55} {model.get('context_length') or NO_CONTEXT:>9}")
    print("\nSet one in .env as DECISION_MODEL and set PLANNER_MODE=decision to use it.")


def main() -> None:
    base_url = get_settings().openrouter_base_url.rstrip("/") + "/"
    with httpx.Client(base_url=base_url, timeout=REQUEST_TIMEOUT_SECONDS) as client:
        models = fetch_models(client, DECISION_MODELS_PATH)
    print_decision_models(free_decision_models(models))


if __name__ == "__main__":
    main()
