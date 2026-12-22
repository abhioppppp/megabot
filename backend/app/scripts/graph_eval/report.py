import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.core.config import Settings
from app.scripts.graph_eval.runner import ModeResult, QuestionResult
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
class VariantReport:
    name: str
    stats: GraphStats
    results: list[QuestionResult]

    def as_json(self) -> dict[str, Any]:
        return {"name": self.name, "stats": asdict(self.stats), "results": [asdict(result) for result in self.results]}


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


def totals(results: Sequence[QuestionResult]) -> list[str]:
    needed_total = sum(len(result.needed) for result in results)
    normal_found = sum(len(result.normal.found) for result in results)
    graph_found = sum(len(result.graph.found) for result in results)
    normal_complete = sum(result.normal.complete(result.needed) for result in results)
    graph_complete = sum(result.graph.complete(result.needed) for result in results)
    used = sum(result.graph.decision == "graph" for result in results)
    added = [item for result in results for item in result.graph.added]
    useful = sum(item["passage"] in result.needed for result in results for item in result.graph.added)
    vector = sum(result.normal.vector_hits for result in results) / max(len(results), 1)
    keyword = sum(result.normal.keyword_hits for result in results) / max(len(results), 1)
    return [
        (
            f"Complete contexts (every needed passage present): normal {normal_complete}/{len(results)}, "
            f"graph {graph_complete}/{len(results)}"
        ),
        f"Needed passages in context: normal {normal_found}/{needed_total}, graph {graph_found}/{needed_total}",
        f"Questions where graph mode was used: {used}/{len(results)}",
        f"Graph passages added: {len(added)}, of which needed: {useful}",
        f"Average normal-search hits per question: vector {vector:.1f}, keyword {keyword:.1f}",
    ]


def render_variant(report: VariantReport) -> str:
    stats = report.stats
    hub_limit = "off (too few chunks)" if stats.hub_limit is None else f"more than {stats.hub_limit} chunks"
    lines = [
        f"Variant: {report.name}",
        f"Entities {stats.entities}, links {stats.links}, parent chunks {stats.parents}, hub rule: {hub_limit}",
        f"Hub entities skipped: {', '.join(stats.hubs) if stats.hubs else 'none'}",
        "",
        f"{'id':<9} {'normal':>6} {'graph':>6}  {'decision':<8} {'reason':<22} added by graph (* = needed)",
    ]
    for result in report.results:
        lines.append(
            f"{result.id:<9} {found_text(result.normal, result.needed):>6} {found_text(result.graph, result.needed):>6}  "
            f"{result.graph.decision:<8} {result.graph.reason:<22} {added_text(result.graph, result.needed)}"
        )
    lines.append("")
    lines.extend(totals(report.results))
    return "\n".join(lines)


def missing_lines(report: VariantReport) -> list[str]:
    lines = []
    for result in report.results:
        missing = [passage for passage in result.needed if passage not in result.graph.found]
        if missing:
            entities = ", ".join(result.graph.entities) or "none"
            lines.append(f"{result.id}: missing {', '.join(missing)}; question entities found: {entities}")
    return lines
