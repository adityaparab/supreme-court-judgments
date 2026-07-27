"""Shared parallel-batch machinery (issue #4).

Two hard-won rules, both paid for in debugging time during issue #3:
- spawn, not fork — MuPDF deadlocks in forked children once the parent touched it;
- no max_tasks_per_child — with tens of thousands of queued tasks it deadlocks the
  executor's management thread on CPython 3.11.

Single-writer pattern: workers only compute and return; the parent process is the
sole DB writer (WAL allows one writer — multi-process writes are SQLITE_BUSY hell).
"""

import multiprocessing
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from typing import TypeVar

J = TypeVar("J")
R = TypeVar("R")


def parallel_map(
    fn: Callable[[J], R],
    jobs: list[J],
    *,
    workers: int | None = None,
    chunksize: int = 64,
    progress: Callable[[], None] | None = None,
) -> Iterator[R]:
    """Run fn over jobs in spawn-context worker processes, yielding ordered results.

    The caller (parent process) consumes results and performs all writes.
    """
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        for result in pool.map(fn, jobs, chunksize=chunksize):
            if progress is not None:
                progress()
            yield result


def batched(iterable: Iterable[R], size: int) -> Iterator[list[R]]:
    """Group an iterable into lists of at most `size` — for batched DB commits."""
    batch: list[R] = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch
