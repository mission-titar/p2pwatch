"""A wait on a loop of its own, in another thread, which the test's thread then wakes."""

import asyncio
import threading
from collections.abc import Coroutine

# Far beyond what a wait takes to suspend: only one that returned at once reaches it.
_SUSPENDED_WITHIN_SECONDS = 1.0


async def _await_telling_it_suspended(
    wait: Coroutine[object, object, None], *, suspended: threading.Event
) -> None:
    waiting = asyncio.create_task(wait)
    for _ in range(5):  # far more turns than a wait takes to suspend
        await asyncio.sleep(0)  # noqa: TID251
    assert not waiting.done()
    suspended.set()
    await waiting


def suspended_on_another_thread(wait: Coroutine[object, object, None]) -> threading.Thread:
    """The thread ``wait`` is suspended on, ended once it returns. Its loop's debug mode refuses a
    wake that skips ``call_soon_threadsafe``; on the test's own loop, the task such a wake strands
    would hang the test's end instead of failing it."""
    suspended = threading.Event()
    thread = threading.Thread(
        target=asyncio.run,
        args=(_await_telling_it_suspended(wait, suspended=suspended),),
        kwargs={"debug": True},
        daemon=True,
    )
    thread.start()
    assert suspended.wait(_SUSPENDED_WITHIN_SECONDS)
    return thread
