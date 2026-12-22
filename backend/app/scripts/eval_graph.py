import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

from app.core.config import Settings, get_settings
from app.db.session import build_engine, build_session_factory
from app.scripts.graph_eval.build import (
    EVAL_ROOT,
    build_database,
    checked_variant_directory,
    extract_entities,
)
from app.scripts.graph_eval.corpus import (
    TERMS_PATH,
    GraphCorpus,
    QuestionSet,
    load_corpus,
    load_question_sets,
    texts_to_embed,
)
from app.scripts.graph_eval.embedding import HashedVectors, VectorSource
from app.scripts.graph_eval.real_embeddings import (
    cache_settings,
    configuration_problem,
    fetch_missing,
    plan_embeddings,
    stored_vectors,
)
from app.scripts.graph_eval.report import (
    SetReport,
    VariantReport,
    graph_stats,
    missing_lines,
    render_variant,
)
from app.scripts.graph_eval.runner import evaluate

VARIANT_WITHOUT_TERMS = "without-terms"
VARIANT_WITH_TERMS = "with-terms"
YES_REQUIRED = "--real-embeddings sends real requests to OpenRouter and uses your daily quota. Add --yes to confirm."


async def run_variant(
    name: str, terms_file: Path | None, corpus: GraphCorpus, sets: list[QuestionSet], vectors: VectorSource
) -> VariantReport:
    built = build_database(checked_variant_directory(name), terms_file, corpus, vectors)
    engine = build_engine(built.settings.app_db_path)
    try:
        session_factory = build_session_factory(engine)
        await extract_entities(built.settings, session_factory, corpus)
        set_reports = [
            SetReport(question_set.name, await evaluate(built, session_factory, vectors, corpus, question_set.questions))
            for question_set in sets
        ]
    finally:
        await engine.dispose()
    return VariantReport(name=name, stats=graph_stats(built.settings), sets=set_reports)


async def run_all(
    terms_file: Path, corpus: GraphCorpus, sets: list[QuestionSet], vectors: VectorSource
) -> list[VariantReport]:
    return [
        await run_variant(VARIANT_WITHOUT_TERMS, None, corpus, sets, vectors),
        await run_variant(VARIANT_WITH_TERMS, terms_file, corpus, sets, vectors),
    ]


async def real_vectors(
    settings: Settings, texts: list[str], confirmed: bool, http_client: httpx.AsyncClient | None = None
) -> VectorSource | None:
    problem = configuration_problem(settings)
    if problem is not None:
        print(problem)
        return None
    plan = await plan_embeddings(settings, texts)
    print(plan.describe())
    if not confirmed:
        print(YES_REQUIRED)
        return None
    sent = await fetch_missing(settings, plan, http_client)
    print(f"Sent {sent} embedding request(s).")
    return await stored_vectors(settings, texts)


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare normal top 8, normal top 11 and graph retrieval on the graph corpus, for the original and the "
            "held-out questions. Makes no requests unless --real-embeddings is given."
        )
    )
    parser.add_argument("--terms", type=Path, default=TERMS_PATH, help="Custom terms file for the second variant")
    parser.add_argument(
        "--real-embeddings",
        action="store_true",
        help="Embed passages and questions with EMBEDDING_MODEL from .env; vectors are saved for reuse",
    )
    parser.add_argument("--yes", action="store_true", help="Confirm the embedding requests --real-embeddings sends")
    return parser.parse_args(argv)


def report_path(real_embeddings: bool) -> Path:
    return EVAL_ROOT / ("report-real-embeddings.json" if real_embeddings else "report.json")


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    corpus = load_corpus()
    sets = load_question_sets(corpus)
    vectors: VectorSource | None = HashedVectors()
    if arguments.real_embeddings:
        vectors = asyncio.run(
            real_vectors(cache_settings(get_settings()), texts_to_embed(corpus, sets), arguments.yes)
        )
    if vectors is None:
        return 2
    print(f"Embeddings: {vectors.label}\n")
    reports = asyncio.run(run_all(arguments.terms, corpus, sets, vectors))
    for report in reports:
        print(render_variant(report))
        missing = missing_lines(report)
        if missing:
            print("\nStill missing with graph:")
            print("\n".join(f"  {line}" for line in missing))
        print("\n" + "-" * 60 + "\n")
    output = report_path(arguments.real_embeddings)
    output.write_text(json.dumps([report.as_json() for report in reports], indent=2), encoding="utf-8")
    print(f"Saved {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
