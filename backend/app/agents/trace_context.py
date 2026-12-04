from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_current_node: ContextVar[str | None] = ContextVar("current_trace_node", default=None)


def current_node() -> str | None:
    return _current_node.get()


@contextmanager
def inside_node(node: str) -> Iterator[None]:
    token = _current_node.set(node)
    try:
        yield
    finally:
        _current_node.reset(token)
