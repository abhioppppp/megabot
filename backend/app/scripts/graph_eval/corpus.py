from pathlib import Path

from pydantic import BaseModel

from app.scripts.planner_eval.dataset import BACKEND_DIR, EvalDataset, load_dataset

GRAPH_QUESTIONS_PATH = BACKEND_DIR / "evals" / "graph_questions.json"
CORPUS_DIR = BACKEND_DIR / "evals" / "graph_corpus"
CORPUS_PATH = CORPUS_DIR / "corpus.json"
TERMS_PATH = CORPUS_DIR / "entity_terms.jsonl"


class CorpusPassage(BaseModel):
    id: str
    text: str


class CorpusDocument(BaseModel):
    id: str
    filename: str
    passages: list[CorpusPassage]


class Expectation(BaseModel):
    needed: list[str]


class GraphCorpus(BaseModel):
    version: int
    note: str = ""
    documents: list[CorpusDocument]
    expectations: dict[str, Expectation]

    def passage_count(self) -> int:
        return sum(len(document.passages) for document in self.documents)


def load_corpus(path: Path = CORPUS_PATH) -> GraphCorpus:
    return GraphCorpus.model_validate_json(path.read_text(encoding="utf-8"))


def load_graph_questions(path: Path = GRAPH_QUESTIONS_PATH) -> EvalDataset:
    return load_dataset(path)
