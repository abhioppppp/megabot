from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from app.scripts.planner_eval.dataset import (
    BACKEND_DIR,
    EvalDataset,
    EvalQuestion,
    load_dataset,
)

GRAPH_QUESTIONS_PATH = BACKEND_DIR / "evals" / "graph_questions.json"
HELDOUT_QUESTIONS_PATH = BACKEND_DIR / "evals" / "graph_questions_heldout.json"
ORIGINAL_SET = "original"
HELDOUT_SET = "held-out"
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


@dataclass(frozen=True)
class QuestionSet:
    name: str
    questions: list[EvalQuestion]


def question_set(name: str, dataset: EvalDataset, corpus: GraphCorpus) -> QuestionSet:
    missing = [question.id for question in dataset.questions if question.id not in corpus.expectations]
    if missing:
        raise ValueError(f"The corpus lists no needed passages for: {', '.join(missing)}")
    return QuestionSet(name=name, questions=list(dataset.questions))


def load_question_sets(corpus: GraphCorpus) -> list[QuestionSet]:
    return [
        question_set(ORIGINAL_SET, load_graph_questions(GRAPH_QUESTIONS_PATH), corpus),
        question_set(HELDOUT_SET, load_graph_questions(HELDOUT_QUESTIONS_PATH), corpus),
    ]


def texts_to_embed(corpus: GraphCorpus, sets: list[QuestionSet]) -> list[str]:
    passages = [passage.text for document in corpus.documents for passage in document.passages]
    questions = [question.question for questions in sets for question in questions.questions]
    return list(dict.fromkeys([*passages, *questions]))
