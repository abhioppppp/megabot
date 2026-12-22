import hashlib
import json
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, cast

from app.services.entity_names import display_name, is_usable_name, normalize_name
from app.services.entity_terms import EntityTerms

if TYPE_CHECKING:
    from spacy.language import Language
    from spacy.pipeline import EntityRuler
    from spacy.tokens import Doc

SPACY_MODEL = "en_core_web_sm"
SPACY_MODEL_DISTRIBUTION = "en-core-web-sm"
EXCLUDED_COMPONENTS: tuple[str, ...] = ("parser", "lemmatizer", "tagger", "attribute_ruler")
RULER_CONFIG: dict[str, object] = {"phrase_matcher_attr": "LOWER", "overwrite_ents": True}
EXTRACTION_REVISION = 1
PIPE_BATCH_SIZE = 32

ENTITY_LABELS: dict[str, str] = {
    "PERSON": "person",
    "ORG": "organisation",
    "PRODUCT": "product",
    "GPE": "place",
    "LOC": "place",
    "FAC": "place",
    "EVENT": "event",
    "WORK_OF_ART": "work",
}


@dataclass(frozen=True)
class FoundEntity:
    normalized_name: str
    name: str
    type: str


@dataclass(frozen=True)
class EntityExtractionRequest:
    texts: tuple[str, ...]
    patterns: tuple[str, ...]
    terms_digest: str


loaded_pipelines: dict[str, "Language"] = {}


def build_pipeline(patterns: tuple[str, ...]) -> "Language":
    import spacy

    pipeline = spacy.load(SPACY_MODEL, exclude=list(EXCLUDED_COMPONENTS))
    if patterns:
        ruler = cast("EntityRuler", pipeline.add_pipe("entity_ruler", before="ner", config=RULER_CONFIG))
        ruler.add_patterns([json.loads(pattern) for pattern in patterns])
    return pipeline


def entity_pipeline(patterns: tuple[str, ...], terms_digest: str) -> "Language":
    pipeline = loaded_pipelines.get(terms_digest)
    if pipeline is None:
        pipeline = build_pipeline(patterns)
        loaded_pipelines.clear()
        loaded_pipelines[terms_digest] = pipeline
    return pipeline


def entities_in(document: "Doc") -> list[FoundEntity]:
    found: dict[str, FoundEntity] = {}
    for span in document.ents:
        entity_type = ENTITY_LABELS.get(span.label_)
        normalized = normalize_name(span.text)
        if entity_type is None or not is_usable_name(normalized) or normalized in found:
            continue
        found[normalized] = FoundEntity(normalized, display_name(span.text), entity_type)
    return list(found.values())


def extract_entities_in_worker(request: EntityExtractionRequest) -> list[list[FoundEntity]]:
    pipeline = entity_pipeline(request.patterns, request.terms_digest)
    return [entities_in(document) for document in pipeline.pipe(request.texts, batch_size=PIPE_BATCH_SIZE)]


def installed_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "missing"


def model_is_installed() -> bool:
    return installed_version(SPACY_MODEL_DISTRIBUTION) != "missing"


def entities_version(terms: EntityTerms) -> str:
    payload = json.dumps(
        [
            EXTRACTION_REVISION,
            installed_version("spacy"),
            installed_version(SPACY_MODEL_DISTRIBUTION),
            sorted(ENTITY_LABELS.items()),
            terms.digest,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
