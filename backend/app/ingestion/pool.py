import asyncio
import multiprocessing
import os
import threading
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import structlog

logger = structlog.get_logger(__name__)


class ParserCrashed(Exception):
    pass


def exit_when_parent_exits() -> None:
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
    os._exit(0)


def start_parent_watchdog() -> None:
    threading.Thread(target=exit_when_parent_exits, name="parent-watchdog", daemon=True).start()


def build_spawn_executor(max_workers: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(
        max_workers=max(max_workers, 1),
        mp_context=multiprocessing.get_context("spawn"),
        initializer=start_parent_watchdog,
    )


class ParserPool:
    def __init__(self, max_workers: int) -> None:
        self._max_workers = max_workers
        self._executor = build_spawn_executor(max_workers)

    async def run[ArgumentType, ResultType](
        self, function: Callable[[ArgumentType], ResultType], argument: ArgumentType
    ) -> ResultType:
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(self._executor, function, argument)
        except BrokenProcessPool as error:
            logger.warning("parser_pool_broken", reason=str(error))
            self._replace_executor()
            raise ParserCrashed("The parser process crashed, for example by running out of memory") from error

    def _replace_executor(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._executor = build_spawn_executor(self._max_workers)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)
