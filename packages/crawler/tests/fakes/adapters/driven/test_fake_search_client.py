from random import Random

import pytest

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from tests.contracts.application.ports.driven.search_client_contract import (
    REPORTED_FILENAME,
    SearchClientContract,
)
from tests.fakes.adapters.driven.fake_search_client import (
    FakeSearchClient,
    make_search_failed,
    make_unreachable,
)
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.domain.observation import draw_file, draw_reported_file


class TestFakeSearchClient(SearchClientContract):
    @pytest.fixture
    def search_client(self, randomness: Random) -> FakeSearchClient:
        reported = draw_reported_file(
            randomness, file=draw_file(randomness), has_media=False, filename=REPORTED_FILENAME
        )
        return FakeSearchClient(results=[(reported,), (reported,)])

    @pytest.fixture
    def search_clock(self) -> MonotonicClock:
        return FakeTime().monotonic

    @pytest.fixture
    def endless_search_client(self) -> FakeSearchClient:
        pytest.skip("its searches all end at once")

    @pytest.fixture
    def unreachable_search_client(self) -> FakeSearchClient:
        return FakeSearchClient(search_failures=[make_unreachable(), make_unreachable()])

    @pytest.fixture
    def refusing_search_client(self) -> FakeSearchClient:
        return FakeSearchClient(search_failures=[make_search_failed(), make_search_failed()])
