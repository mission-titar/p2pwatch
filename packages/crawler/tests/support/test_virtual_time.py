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


def test_a_marked_test_requesting_the_virtual_loop_fixture_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(
        """
        [pytest]
        markers = virtual_time
        asyncio_default_fixture_loop_scope = function
        """
    )
    pytester.makepyfile(
        """
        import pytest

        from tests.support.virtual_time import VirtualLoop


        @pytest.mark.virtual_time
        @pytest.mark.asyncio
        async def test_marked(virtual_loop: VirtualLoop) -> None:
            pass


        def test_unmarked() -> None:
            pass
        """
    )

    outcome = pytester.runpytest("-p", "tests.support.virtual_time")

    outcome.assert_outcomes(errors=1)
    outcome.stdout.fnmatch_lines(["*test_marked*virtual_loop*running_virtual_loop()*"])
