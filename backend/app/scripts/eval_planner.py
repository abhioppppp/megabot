import argparse
import asyncio
import sys
from dataclasses import replace
from pathlib import Path

from app.agents.planner.decision import DecisionThresholds
from app.core.config import PlannerMode, Settings, get_settings
from app.db.session import build_engine, build_session_factory
from app.llm.fake_openrouter import build_fake_openrouter_client
from app.llm.services import build_llm_services
from app.scripts.planner_eval.dataset import DATASET_PATH, load_dataset
from app.scripts.planner_eval.records import read_records, write_records
from app.scripts.planner_eval.runner import PlanningServices, run_evaluation
from app.scripts.planner_eval.scoring import (
    DEFAULT_MULTI_HOP_THRESHOLD,
    build_report,
    render_report,
    rescore,
)
from app.scripts.planner_eval.tools import evaluation_registry

PLANNERS: tuple[PlannerMode, ...] = ("llm", "decision")
YES_REQUIRED = (
    "This sends real requests to OpenRouter and uses your daily quota (about 1 to 3 requests per question). "
    "Add --yes to confirm."
)


def progress_path(settings: Settings, run_name: str) -> Path:
    return settings.data_dir / "evals" / f"planner-{run_name}.jsonl"


def eval_settings(planner: PlannerMode) -> Settings:
    return get_settings().model_copy(update={"planner_mode": planner})


def configuration_problem(settings: Settings) -> str | None:
    if not settings.openrouter_api_key and not settings.e2e_fake_llm:
        return "OPENROUTER_API_KEY is not set in .env."
    if not settings.router_models:
        return "ROUTER_MODELS is empty in .env."
    if settings.planner_mode == "decision" and not settings.decision_model:
        return "DECISION_MODEL is empty in .env."
    return None


async def run_command(arguments: argparse.Namespace) -> int:
    if not arguments.yes:
        print(YES_REQUIRED)
        return 2
    settings = eval_settings(arguments.planner)
    problem = configuration_problem(settings)
    if problem is not None:
        print(problem)
        return 2
    dataset = load_dataset(arguments.dataset)
    engine = build_engine(settings.app_db_path)
    client = build_fake_openrouter_client(settings) if settings.e2e_fake_llm else None
    services = build_llm_services(settings, engine, build_session_factory(engine), http_client=client)
    path = progress_path(settings, arguments.run_name or arguments.planner)
    try:
        planning = PlanningServices(settings, services.gateway, services.decisions, evaluation_registry(settings))
        outcome = await run_evaluation(dataset, planning, arguments.planner, path, arguments.limit)
    finally:
        await services.close()
        await engine.dispose()
    print(f"\nPlanned {outcome.planned} questions. Progress file: {path}\n")
    print_report(path, DecisionThresholds.from_settings(settings), DEFAULT_MULTI_HOP_THRESHOLD)
    return 1 if outcome.stopped_reason else 0


def print_report(path: Path, thresholds: DecisionThresholds, multi_hop_threshold: float) -> None:
    records = list(read_records(path).values())
    print(render_report(build_report(records, thresholds, multi_hop_threshold)))


def report_command(arguments: argparse.Namespace) -> int:
    thresholds = DecisionThresholds.from_settings(get_settings())
    for index, path in enumerate(arguments.runs):
        if index:
            print("\n" + "-" * 60 + "\n")
        print(f"Run file: {path}")
        print_report(path, thresholds, arguments.multi_hop_threshold)
    return 0


def chosen_thresholds(arguments: argparse.Namespace, settings: Settings) -> DecisionThresholds:
    defaults = DecisionThresholds.from_settings(settings)
    return replace(
        defaults,
        confidence=defaults.confidence if arguments.confidence is None else arguments.confidence,
        guard_allow=defaults.guard_allow if arguments.guard_allow is None else arguments.guard_allow,
        guard_block=defaults.guard_block if arguments.guard_block is None else arguments.guard_block,
        rewrite=defaults.rewrite if arguments.rewrite is None else arguments.rewrite,
    )


def rescore_command(arguments: argparse.Namespace) -> int:
    settings = get_settings()
    thresholds = chosen_thresholds(arguments, settings)
    if thresholds.guard_allow >= thresholds.guard_block:
        print("--guard-allow must be lower than --guard-block.")
        return 2
    records = list(read_records(arguments.run).values())
    llm_records = read_records(arguments.llm_run) if arguments.llm_run else {}
    rescored = rescore(records, load_dataset(arguments.dataset), evaluation_registry(settings), thresholds, llm_records)
    print(f"Rescored {arguments.run} offline with {thresholds}. No requests were sent.\n")
    print(render_report(build_report(rescored, thresholds, arguments.multi_hop_threshold)))
    if arguments.save:
        write_records(arguments.save, rescored)
        print(f"\nSaved the rescored records to {arguments.save}")
    return 0


def probability(text: str) -> float:
    value = float(text)
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def add_run_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    run = commands.add_parser("run", help="plan the evaluation questions with real requests")
    run.add_argument("--planner", choices=PLANNERS, required=True)
    run.add_argument("--yes", action="store_true", help="confirm that real requests and quota will be used")
    run.add_argument("--limit", type=positive_int, help="plan at most this many new questions in this run")
    run.add_argument("--run-name", help="progress file name, default: the planner name")
    run.add_argument("--dataset", type=Path, default=DATASET_PATH)


def add_report_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    report = commands.add_parser("report", help="print the report of saved runs, no requests")
    report.add_argument("runs", type=Path, nargs="+")
    report.add_argument("--multi-hop-threshold", type=probability, default=DEFAULT_MULTI_HOP_THRESHOLD)


def add_rescore_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    rescoring = commands.add_parser("rescore", help="rescore a saved decision run with other thresholds, no requests")
    rescoring.add_argument("run", type=Path)
    rescoring.add_argument("--llm-run", type=Path, help="saved llm run that answers questions that would fall back")
    rescoring.add_argument("--confidence", type=probability)
    rescoring.add_argument("--guard-allow", type=probability)
    rescoring.add_argument("--guard-block", type=probability)
    rescoring.add_argument("--rewrite", type=probability)
    rescoring.add_argument("--multi-hop-threshold", type=probability, default=DEFAULT_MULTI_HOP_THRESHOLD)
    rescoring.add_argument("--save", type=Path, help="write the rescored records to this file")
    rescoring.add_argument("--dataset", type=Path, default=DATASET_PATH)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eval_planner", description="Evaluate the planning step only.")
    commands = parser.add_subparsers(dest="command", required=True)
    add_run_parser(commands)
    add_report_parser(commands)
    add_rescore_parser(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if arguments.command == "run":
        return asyncio.run(run_command(arguments))
    if arguments.command == "report":
        return report_command(arguments)
    return rescore_command(arguments)


if __name__ == "__main__":
    sys.exit(main())
