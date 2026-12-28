import math
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

PASSAGE = "passage"
ENTITY = "entity"
MAX_ITERATIONS = 100
TOLERANCE = 1e-10

type Node = tuple[str, int]


@dataclass(frozen=True)
class EntityGraph:
    passage_entities: dict[int, frozenset[int]]
    entity_passages: dict[int, frozenset[int]] = field(init=False)

    def __post_init__(self) -> None:
        passages_of: dict[int, set[int]] = {}
        for passage, entities in self.passage_entities.items():
            for entity in entities:
                passages_of.setdefault(entity, set()).add(passage)
        object.__setattr__(
            self, "entity_passages", {entity: frozenset(passages) for entity, passages in passages_of.items()}
        )


def rarity_weight(user_passages: int, passages_with_entity: int) -> float:
    return math.log(1 + max(user_passages, 1) / max(passages_with_entity, 1))


def rarity_weights(user_passages: int, passages_per_entity: Mapping[int, int]) -> dict[int, float]:
    return {entity: rarity_weight(user_passages, count) for entity, count in passages_per_entity.items()}


def normalized(weights: Mapping[Node, float]) -> dict[Node, float]:
    total = sum(weight for weight in weights.values() if weight > 0)
    if total <= 0:
        return {}
    return {node: weight / total for node, weight in weights.items() if weight > 0}


def restart_vector(
    question_entities: Iterable[int], seed_passages: Iterable[int], weights: Mapping[int, float], graph: EntityGraph
) -> dict[Node, float]:
    entity_part = normalized(
        {(ENTITY, entity): weights.get(entity, 0.0) for entity in question_entities if entity in graph.entity_passages}
    )
    passage_part = normalized({(PASSAGE, passage): 1.0 for passage in seed_passages if passage in graph.passage_entities})
    parts = [part for part in (entity_part, passage_part) if part]
    combined: dict[Node, float] = {}
    for part in parts:
        for node, weight in part.items():
            combined[node] = combined.get(node, 0.0) + weight / len(parts)
    return combined


def step_from_passage(
    passage: int, mass: float, graph: EntityGraph, weights: Mapping[int, float], target: dict[Node, float]
) -> float:
    entities = graph.passage_entities.get(passage, frozenset())
    total = sum(weights.get(entity, 0.0) for entity in entities)
    if total <= 0:
        return mass
    for entity in entities:
        node = (ENTITY, entity)
        target[node] = target.get(node, 0.0) + mass * weights.get(entity, 0.0) / total
    return 0.0


def step_from_entity(entity: int, mass: float, graph: EntityGraph, target: dict[Node, float]) -> float:
    passages = graph.entity_passages.get(entity, frozenset())
    if not passages:
        return mass
    share = mass / len(passages)
    for passage in passages:
        node = (PASSAGE, passage)
        target[node] = target.get(node, 0.0) + share
    return 0.0


def walk_once(
    scores: Mapping[Node, float],
    graph: EntityGraph,
    weights: Mapping[int, float],
    restart: Mapping[Node, float],
    restart_probability: float,
) -> dict[Node, float]:
    moved: dict[Node, float] = {}
    dangling = 0.0
    for (kind, identifier), mass in scores.items():
        if kind == PASSAGE:
            dangling += step_from_passage(identifier, mass, graph, weights, moved)
        else:
            dangling += step_from_entity(identifier, mass, graph, moved)
    following = 1.0 - restart_probability
    updated = {node: following * mass for node, mass in moved.items()}
    for node, weight in restart.items():
        updated[node] = updated.get(node, 0.0) + (restart_probability + following * dangling) * weight
    return updated


def change_between(before: Mapping[Node, float], after: Mapping[Node, float]) -> float:
    return sum(abs(after.get(node, 0.0) - before.get(node, 0.0)) for node in set(before) | set(after))


def personalized_pagerank(
    graph: EntityGraph,
    weights: Mapping[int, float],
    restart: Mapping[Node, float],
    restart_probability: float,
) -> dict[Node, float]:
    if not restart:
        return {}
    scores = dict(restart)
    for _ in range(MAX_ITERATIONS):
        updated = walk_once(scores, graph, weights, restart, restart_probability)
        if change_between(scores, updated) < TOLERANCE:
            return updated
        scores = updated
    return scores


def passage_scores(scores: Mapping[Node, float]) -> dict[int, float]:
    return {identifier: score for (kind, identifier), score in scores.items() if kind == PASSAGE}


def entity_paths(graph: EntityGraph, sources: Iterable[int]) -> dict[int, tuple[int, ...]]:
    previous: dict[int, int | None] = {}
    queue: deque[int] = deque()
    for entity in sorted(set(sources)):
        if entity in graph.entity_passages:
            previous[entity] = None
            queue.append(entity)
    visited_passages: set[int] = set()
    best: dict[int, tuple[int, ...]] = {}
    while queue:
        entity = queue.popleft()
        path = path_to(entity, previous)
        for passage in sorted(graph.entity_passages[entity]):
            if passage in visited_passages:
                continue
            visited_passages.add(passage)
            best[passage] = path
            for onward in sorted(graph.passage_entities[passage]):
                if onward not in previous:
                    previous[onward] = entity
                    queue.append(onward)
    return best


def path_to(entity: int, previous: Mapping[int, int | None]) -> tuple[int, ...]:
    chain = [entity]
    step = previous.get(entity)
    while step is not None:
        chain.append(step)
        step = previous.get(step)
    return tuple(reversed(chain))
