import httpx

from app.core.config import Settings

APP_TITLE = "GenWorksBot"
CONNECT_TIMEOUT_SECONDS = 10.0


def build_openrouter_client(settings: Settings) -> httpx.AsyncClient:
    headers = {"X-Title": APP_TITLE}
    if settings.openrouter_api_key:
        headers["Authorization"] = f"Bearer {settings.openrouter_api_key}"
    return httpx.AsyncClient(
        base_url=settings.openrouter_base_url.rstrip("/") + "/",
        headers=headers,
        timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS),
    )
