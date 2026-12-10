import asyncio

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
