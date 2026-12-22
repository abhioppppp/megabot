import argparse
import asyncio
import json
import sys
from pathlib import Path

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
    load_corpus,
    load_graph_questions,
)
from app.scripts.graph_eval.report import (
    VariantReport,
    graph_stats,
    missing_lines,
    render_variant,
)
from app.scripts.graph_eval.runner import evaluate
from app.scripts.planner_eval.dataset import EvalQuestion

VARIANT_WITHOUT_TERMS = "without-terms"
VARIANT_WITH_TERMS = "with-terms"


async def run_variant(
    name: str, terms_file: Path | None, corpus: GraphCorpus, questions: list[EvalQuestion]
) -> VariantReport:
    built = build_database(checked_variant_directory(name), terms_file, corpus)
    engine = build_engine(built.settings.app_db_path)
    try:
        session_factory = build_session_factory(engine)
        await extract_entities(built.settings, session_factory, corpus)
        results = await evaluate(built, session_factory, corpus, questions)
    finally:
        await engine.dispose()
    return VariantReport(name=name, stats=graph_stats(built.settings), results=results)


async def run_all(terms_file: Path) -> list[VariantReport]:
    corpus = load_corpus()
    questions = [question for question in load_graph_questions().questions if question.id in corpus.expectations]
    return [
        await run_variant(VARIANT_WITHOUT_TERMS, None, corpus, questions),
        await run_variant(VARIANT_WITH_TERMS, terms_file, corpus, questions),
    ]


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare normal and graph retrieval on the multi-hop corpus. Makes no LLM or embedding requests."
    )
    parser.add_argument("--terms", type=Path, default=TERMS_PATH, help="Custom terms file for the second variant")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    reports = asyncio.run(run_all(arguments.terms))
    for report in reports:
        print(render_variant(report))
        missing = missing_lines(report)
        if missing:
            print("Still missing with graph:")
            print("\n".join(f"  {line}" for line in missing))
        print("\n" + "-" * 60 + "\n")
    output = EVAL_ROOT / "report.json"
    output.write_text(json.dumps([report.as_json() for report in reports], indent=2), encoding="utf-8")
    print(f"Saved {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
