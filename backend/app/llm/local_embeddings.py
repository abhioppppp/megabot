import asyncio
import os
from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import Any

from app.core.config import Settings
from app.llm.errors import LLMConfigurationError, LocalEmbeddingFailed

INFERENCE_BATCH_SIZE = 16


def fastembed_model_class() -> Any:
    from fastembed import TextEmbedding

    return TextEmbedding


def local_model_dimension(model: str) -> int | None:
    for description in fastembed_model_class().list_supported_models():
        if str(description["model"]).lower() == model.lower():
            return int(description["dim"])
    return None


def keep_downloads_in(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(directory / "hf"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class LocalEmbeddingModel:
    def __init__(self, settings: Settings) -> None:
        self._name = settings.embedding_model
        self._directory = settings.local_models_dir
        self._model: Any | None = None
        self._lock = Lock()

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._embed_now, list(texts))

    def _embed_now(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            model = self._loaded()
            try:
                return [vector.tolist() for vector in model.embed(texts, batch_size=INFERENCE_BATCH_SIZE)]
            except Exception as error:
                raise LocalEmbeddingFailed(f"The local embedding model {self._name} failed: {error}") from error

    def _loaded(self) -> Any:
        if self._model is None:
            self._model = self._load()
        return self._model

    def _load(self) -> Any:
        keep_downloads_in(self._directory)
        model_class = fastembed_model_class()
        try:
            return model_class(self._name, cache_dir=str(self._directory), local_files_only=True)
        except (ValueError, OSError):
            return self._download(model_class)

    def _download(self, model_class: Any) -> Any:
        try:
            return model_class(self._name, cache_dir=str(self._directory))
        except Exception as error:
            raise LLMConfigurationError(
                f"The local embedding model {self._name} is not in {self._directory} and could not be downloaded: {error}"
            ) from error
