import json
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.scripts.eval_graph import real_vectors
from app.scripts.graph_eval.build import UnsafeEvalDirectory, checked_variant_directory
from app.scripts.graph_eval.corpus import (
    HELDOUT_SET,
    ORIGINAL_SET,
    load_corpus,
    load_question_sets,
    texts_to_embed,
)
from app.scripts.graph_eval.embedding import MissingVector, StoredVectors
from app.scripts.graph_eval.real_embeddings import cache_settings
from app.scripts.graph_eval.report import SetReport, render_set
from app.scripts.graph_eval.runner import ModeResult, QuestionResult
from tests.conftest import build_test_settings

EMBEDDING_DIMENSION = 8


def mode(found: list[str], added: list[str] | None = None, decision: str = "off") -> ModeResult:
    return ModeResult(
        context=list(found),
        found=list(found),
        vector_hits=0,
        keyword_hits=0,
        decision=decision,
        reason="",
        entities=[],
        short_names=[],
        added=[{"passage": passage, "path": ["A", "B"]} for passage in added or []],
    )


def result(question_id: str, needed: list[str], normal: list[str], wider: list[str], graph: ModeResult) -> QuestionResult:
    return QuestionResult(
        id=question_id,
        question="?",
        multi_hop=True,
        needed=needed,
        normal=mode(normal),
        wider=mode(wider),
        graph=graph,
    )


class CountingEmbeddings:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        texts = list(payload["input"])
        self.batches.append(texts)
        data = [
            {"index": index, "embedding": [float(len(text) % 7 + 1)] + [0.5] * (EMBEDDING_DIMENSION - 1)}
            for index, text in enumerate(texts)
        ]
        return httpx.Response(200, json={"data": data, "usage": {"prompt_tokens": 3}})

    def client(self, settings: Settings) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=settings.openrouter_base_url.rstrip("/") + "/", transport=httpx.MockTransport(self.handle)
        )


@pytest.fixture
def embedding_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(
        tmp_path / "data",
        embedding_dim=EMBEDDING_DIMENSION,
        embedding_model="test/embedder",
        openrouter_api_key="dummy-key",
        embed_batch_size=2,
    )
    return cache_settings(settings, tmp_path / "embedding-cache")


def test_held_out_questions_are_separate_and_all_have_needed_passages() -> None:
    corpus = load_corpus()
    sets = {question_set.name: question_set.questions for question_set in load_question_sets(corpus)}

    original = sets[ORIGINAL_SET]
    held_out = sets[HELDOUT_SET]
    assert len(original) == 10
    assert len(held_out) == 20
    assert sum(question.expected_multi_hop for question in held_out) == 14
    assert not {question.id for question in original} & {question.id for question in held_out}
    passages = {passage.id for document in corpus.documents for passage in document.passages}
    assert all(set(corpus.expectations[question.id].needed) <= passages for question in held_out)


def test_lost_passages_are_the_ones_normal_top_8_found_and_graph_did_not() -> None:
    lossy = result("q1", ["p1", "p2", "p3"], ["p1", "p2"], ["p1", "p2", "p3"], mode(["p1", "p3"], ["p3"], "graph"))
    clean = result("q2", ["p4"], [], [], mode(["p4"], ["p4"], "graph"))

    assert lossy.lost == ["p2"]
    assert clean.lost == []
    text = "\n".join(render_set(SetReport("original", [lossy, clean])))
    assert "Complete contexts: normal top 8 0/2, normal top 11 1/2, graph 1/2" in text
    assert "Needed passages found: normal top 8 2/4, normal top 11 3/4, graph 3/4" in text
    assert "Needed passages lost because of the graph: 1 (q1: p2)" in text
    assert "graph passages added: 2, of which needed: 2" in text


async def test_real_embeddings_print_the_request_count_and_send_nothing_without_yes(
    embedding_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    embeddings = CountingEmbeddings()
    texts = ["alpha", "beta", "gamma", "delta", "epsilon", "alpha"]

    vectors = await real_vectors(embedding_settings, texts, False, embeddings.client(embedding_settings))

    assert vectors is None
    assert embeddings.batches == []
    output = capsys.readouterr().out
    assert "5 texts, 0 already saved" in output
    assert "This sends 3 embedding request(s) of up to 2 texts." in output
    assert output.index("This sends 3") < output.index("Add --yes")


async def test_real_embeddings_are_batched_saved_and_reused(
    embedding_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    embeddings = CountingEmbeddings()
    texts = ["alpha", "beta", "gamma", "delta", "epsilon"]

    first = await real_vectors(embedding_settings, texts, True, embeddings.client(embedding_settings))
    second = await real_vectors(embedding_settings, [*texts, "zeta"], True, embeddings.client(embedding_settings))

    assert [len(batch) for batch in embeddings.batches] == [2, 2, 1, 1]
    assert embeddings.batches[-1] == ["zeta"]
    assert isinstance(first, StoredVectors) and isinstance(second, StoredVectors)
    assert len(second.vector_for("zeta")) == EMBEDDING_DIMENSION
    with pytest.raises(MissingVector):
        first.vector_for("never embedded")
    output = capsys.readouterr().out
    assert "5 already saved" in output and "This sends 1 embedding request(s)" in output
    assert (embedding_settings.data_dir / "app.db").exists()


def test_eval_texts_cover_every_passage_and_question_once() -> None:
    corpus = load_corpus()
    sets = load_question_sets(corpus)

    texts = texts_to_embed(corpus, sets)

    assert len(texts) == len(set(texts)) == corpus.passage_count() + 30


def test_variant_directories_stay_under_the_eval_root(tmp_path: Path) -> None:
    assert checked_variant_directory("with-terms", tmp_path) == (tmp_path / "with-terms").resolve()
    with pytest.raises(UnsafeEvalDirectory):
        checked_variant_directory("../outside", tmp_path)
