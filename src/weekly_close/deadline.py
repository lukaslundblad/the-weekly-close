"""Run work in threads with a time limit, so one stuck call can't stall a run.

Network libraries set timeouts per request, but a stock makes about ten
requests, a slow server can trickle bytes forever and a first import can
block on a busy disk. ``map_with_deadline`` gives every item its own budget:
an item still running when its time is up gets a fallback result and the run
moves on. The stuck thread is a daemon and is left behind; it can't be
killed, but it no longer holds up the report or the program's exit.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable

log = logging.getLogger(__name__)


def map_with_deadline[T, R](
    fn: Callable[[T], R],
    items: Iterable[T],
    *,
    workers: int,
    timeout: float,
    on_timeout: Callable[[T], R],
) -> list[R]:
    """``[fn(item) for item in items]``, ``workers`` at a time, in order.

    An item that takes longer than ``timeout`` seconds from its own start gets
    ``on_timeout(item)`` instead, and frees its slot for the next item. An
    exception from ``fn`` is raised here, as with ``ThreadPoolExecutor.map``.
    """
    items = list(items)
    count = len(items)
    results: list = [None] * count
    errors: list[BaseException | None] = [None] * count
    started_at = [0.0] * count
    started = [threading.Event() for _ in range(count)]
    finished = [threading.Event() for _ in range(count)]
    abandoned = [False] * count
    slots = threading.Semaphore(max(1, workers))
    lock = threading.Lock()

    def run(index: int) -> None:
        try:
            results[index] = fn(items[index])
        except BaseException as exc:  # handed to the caller below
            errors[index] = exc
        finally:
            with lock:
                finished[index].set()
                if not abandoned[index]:
                    slots.release()

    def launch() -> None:
        for index in range(count):
            slots.acquire()
            started_at[index] = time.monotonic()
            started[index].set()
            threading.Thread(target=run, args=(index,), daemon=True, name=f"deadline-{index}").start()

    threading.Thread(target=launch, daemon=True, name="deadline-launcher").start()

    output: list[R] = []
    for index, item in enumerate(items):
        started[index].wait()
        remaining = started_at[index] + timeout - time.monotonic()
        if not finished[index].wait(max(0.0, remaining)):
            with lock:
                if not finished[index].is_set():
                    abandoned[index] = True
                    slots.release()  # the stuck thread keeps running, but not in a slot
            if abandoned[index]:
                log.warning("%s: no answer after %.0f s, skipped", item, timeout)
                output.append(on_timeout(item))
                continue
        if errors[index] is not None:
            raise errors[index]
        output.append(results[index])
    return output


def call_with_deadline[R](fn: Callable[[], R], *, timeout: float, on_timeout: Callable[[], R], name: str) -> R:
    """``fn()`` with a time limit; ``on_timeout()`` when it takes longer."""
    return map_with_deadline(
        lambda _: fn(), [name], workers=1, timeout=timeout, on_timeout=lambda _: on_timeout()
    )[0]
