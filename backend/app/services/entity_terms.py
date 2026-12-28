import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

TermLabel = Literal["PERSON", "ORG", "PRODUCT", "GPE", "LOC", "FAC", "EVENT", "WORK_OF_ART"]


class EntityTermsError(ValueError):
    pass


class TermPattern(BaseModel):
    label: TermLabel
    pattern: str | list[dict[str, Any]]


@dataclass(frozen=True)
class EntityTerms:
    patterns: tuple[str, ...] = ()
    digest: str = "none"

    def decoded(self) -> list[dict[str, Any]]:
        return [json.loads(pattern) for pattern in self.patterns]


NO_TERMS = EntityTerms()


def parse_term_line(line: str, number: int, path: Path) -> TermPattern:
    try:
        return TermPattern.model_validate_json(line)
    except ValidationError as error:
        raise EntityTermsError(f"{path} line {number} is not a valid entity term: {error.errors()[0]['msg']}") from error


def load_entity_terms(path: Path | None) -> EntityTerms:
    if path is None:
        return NO_TERMS
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as error:
        raise EntityTermsError(f"Cannot read GRAPH_ENTITY_TERMS_FILE {path}: {error}") from error
    lines = [(number, line.strip()) for number, line in enumerate(raw.splitlines(), start=1)]
    terms = [parse_term_line(line, number, path) for number, line in lines if line]
    patterns = tuple(json.dumps(term.model_dump(), sort_keys=True) for term in terms)
    digest = hashlib.sha256("\n".join(patterns).encode("utf-8")).hexdigest()[:16]
    return EntityTerms(patterns=patterns, digest=digest)
