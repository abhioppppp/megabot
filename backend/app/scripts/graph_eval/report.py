import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.core.config import Settings
from app.scripts.graph_eval.runner import (
    NORMAL_TOP_N,
    WIDER_TOP_N,
    ModeResult,
    QuestionResult,
)
from app.services.graph_retrieval import GraphLimits, hub_limit_for

PATH_SEPARATOR = " -> "


@dataclass(frozen=True)
class GraphStats:
    entities: int
    links: int
    parents: int
    hub_limit: int | None
    hubs: list[str]


@dataclass(frozen=True)
class SetReport:
    name: str
    results: list[QuestionResult]

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "results": [{**asdict(result), "lost": result.lost} for result in self.results],
        }


@dataclass(frozen=True)
class VariantReport:
    name: str
    stats: GraphStats
    sets: list[SetReport]

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "stats": asdict(self.stats),
            "sets": [question_set.as_json() for question_set in self.sets],
        }


def graph_stats(settings: Settings) -> GraphStats:
    with sqlite3.connect(settings.app_db_path) as connection:
        entities = int(connection.execute("SELECT count(*) FROM entities").fetchone()[0])
        links = int(connection.execute("SELECT count(*) FROM chunk_entities").fetchone()[0])
        parents = int(connection.execute("SELECT count(*) FROM chunks WHERE parent_chunk_id IS NULL").fetchone()[0])
        hub_limit = hub_limit_for(parents, GraphLimits.from_settings(settings))
        rows = connection.execute(
            "SELECT entities.name, count(*) AS uses FROM chunk_entities JOIN entities ON entities.id = entity_id "
            "GROUP BY entities.id HAVING uses > ? ORDER BY uses DESC, entities.name",
            (parents + 1 if hub_limit is None else hub_limit,),
        ).fetchall()
    return GraphStats(entities, links, parents, hub_limit, [f"{name} ({uses})" for name, uses in rows])


def found_text(mode: ModeResult, needed: Sequence[str]) -> str:
    return f"{len(mode.found)}/{len(needed)}"


def added_text(mode: ModeResult, needed: Sequence[str]) -> str:
    if not mode.added:
        return "-"
    parts = []
    for item in mode.added:
        marker = "*" if item["passage"] in needed else ""
        parts.append(f"{item['passage']}{marker} ({PATH_SEPARATOR.join(item['path'])})")
    return "; ".join(parts)


def count_where(results: Sequence[QuestionResult], test: Callable[[QuestionResult], bool]) -> int:
    return sum(1 for result in results if test(result))


def mode_totals(results: Sequence[QuestionResult], pick: Callable[[QuestionResult], ModeResult]) -> tuple[int, int]:
    complete = count_where(results, lambda result: pick(result).complete(result.needed))
    found = sum(len(pick(result).found) for result in results)
    return complete, found


def totals(label: str, results: Sequence[QuestionResult]) -> list[str]:
    if not results:
        return []
    count = len(results)
    needed_total = sum(len(result.needed) for result in results)
    normal = mode_totals(results, lambda result: result.normal)
    wider = mode_totals(results, lambda result: result.wider)
    graph = mode_totals(results, lambda result: result.graph)
    lost = [f"{result.id}: {', '.join(result.lost)}" for result in results if result.lost]
    added = [item for result in results for item in result.graph.added]
    useful = sum(item["passage"] in result.needed for result in results for item in result.graph.added)
    used = count_where(results, lambda result: result.graph.decision == "graph")
    return [
        f"{label} ({count} questions, {needed_total} needed passages)",
        (
            f"  Complete contexts: normal top {NORMAL_TOP_N} {normal[0]}/{count}, "
            f"normal top {WIDER_TOP_N} {wider[0]}/{count}, graph {graph[0]}/{count}"
        ),
        (
            f"  Needed passages found: normal top {NORMAL_TOP_N} {normal[1]}/{needed_total}, "
            f"normal top {WIDER_TOP_N} {wider[1]}/{needed_total}, graph {graph[1]}/{needed_total}"
        ),
        f"  Needed passages lost because of the graph: {sum(len(result.lost) for result in results)}"
        + (f" ({'; '.join(lost)})" if lost else ""),
        f"  Graph mode used: {used}/{count}; graph passages added: {len(added)}, of which needed: {useful}",
    ]


def render_set(question_set: SetReport) -> list[str]:
    results = question_set.results
    lines = [
        f"Question set: {question_set.name}",
        (
            f"{'id':<9} {'top' + str(NORMAL_TOP_N):>6} {'top' + str(WIDER_TOP_N):>6} {'graph':>6} {'lost':>5}  "
            f"{'decision':<8} {'reason':<22} added by graph (* = needed)"
        ),
    ]
    for result in results:
        lines.append(
            f"{result.id:<9} {found_text(result.normal, result.needed):>6} {found_text(result.wider, result.needed):>6} "
            f"{found_text(result.graph, result.needed):>6} {len(result.lost):>5}  "
            f"{result.graph.decision:<8} {result.graph.reason:<22} {added_text(result.graph, result.needed)}"
        )
    lines.append("")
    multi_hop = [result for result in results if result.multi_hop]
    single_hop = [result for result in results if not result.multi_hop]
    lines.extend(totals(f"All {question_set.name}", results))
    if multi_hop and single_hop:
        lines.extend(totals("  Multi-hop only", multi_hop))
        lines.extend(totals("  Single-hop only", single_hop))
    return lines


def render_variant(report: VariantReport) -> str:
    stats = report.stats
    hub_limit = "off (too few chunks)" if stats.hub_limit is None else f"more than {stats.hub_limit} chunks"
    lines = [
        f"Variant: {report.name}",
        f"Entities {stats.entities}, links {stats.links}, parent chunks {stats.parents}, hub rule: {hub_limit}",
        f"Hub entities: {', '.join(stats.hubs) if stats.hubs else 'none'}",
    ]
    for question_set in report.sets:
        lines.append("")
        lines.extend(render_set(question_set))
    return "\n".join(lines)


def missing_lines(report: VariantReport) -> list[str]:
    lines = []
    for question_set in report.sets:
        for result in question_set.results:
            missing = [passage for passage in result.needed if passage not in result.graph.found]
            if missing:
                entities = ", ".join(result.graph.entities) or "none"
                lines.append(f"{result.id}: missing {', '.join(missing)}; question entities found: {entities}")
    return lines
