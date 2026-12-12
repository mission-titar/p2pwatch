import asyncio
import socket
from contextlib import closing

import pytest

from tests.support.virtual_time import VirtualLoop, running_virtual_loop


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_test_marked_virtual_time_runs_on_a_virtual_loop() -> None:
    assert isinstance(asyncio.get_running_loop(), VirtualLoop)


@pytest.mark.asyncio
async def test_a_test_without_the_mark_reads_no_virtual_loop() -> None:
    with pytest.raises(RuntimeError, match="mark it virtual_time"):
        running_virtual_loop()


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_wake_through_call_soon_threadsafe_runs_at_the_same_virtual_time() -> None:
    loop = running_virtual_loop()
    woken = asyncio.Event()
    before = loop.time()
    loop.call_soon_threadsafe(woken.set)
    await woken.wait()
    assert loop.time() == before


def test_a_virtual_loop_refuses_any_other_ready_io() -> None:
    reading, writing = socket.socketpair()
    with reading, writing, closing(VirtualLoop()) as loop:
        loop.add_reader(reading, reading.recv, 1)
        writing.send(b"\0")
        loop.call_soon(loop.stop)
        with pytest.raises(AssertionError, match="I/O is ready"):
            loop.run_forever()
