from collections.abc import Iterator
from typing import Any

import numpy
import pytest

LOCAL_MODEL = "test/local-embedding"
LOCAL_DIMENSION = 4


class FakeTextEmbedding:
    def __init__(self) -> None:
        self.seen: list[str] = []
        self.loads: list[bool] = []
        self.downloaded = True
        self.online = True

    def __call__(self, name: str, cache_dir: str, local_files_only: bool = False) -> "FakeTextEmbedding":
        self.loads.append(local_files_only)
        if local_files_only and not self.downloaded:
            raise ValueError("not in the cache")
        if not local_files_only and not self.online:
            raise ConnectionError("no internet")
        return self

    def list_supported_models(self) -> list[dict[str, Any]]:
        return [{"model": LOCAL_MODEL, "dim": LOCAL_DIMENSION}]

    def embed(self, texts: list[str], batch_size: int) -> Iterator[Any]:
        self.seen.extend(texts)
        for text in texts:
            yield numpy.array([float(len(text)), 1.0, 2.0, 3.0], dtype=numpy.float32)


def install_fake_fastembed(monkeypatch: pytest.MonkeyPatch) -> FakeTextEmbedding:
    fake = FakeTextEmbedding()
    monkeypatch.setattr("app.llm.local_embeddings.fastembed_model_class", lambda: fake)
    monkeypatch.setattr("app.llm.local_embeddings.keep_downloads_in", lambda directory: None)
    return fake
