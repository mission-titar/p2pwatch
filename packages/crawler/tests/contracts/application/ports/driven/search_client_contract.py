"""The promise of the ``SearchClient`` port: an outage or a refusal raises its client error, never
an error that would read as a bug."""

from abc import ABC, abstractmethod
from datetime import timedelta

import pytest

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.search_client import SearchClient
from p2pwatch.domain.client_errors import ClientUnreachableError, SearchFailedError
from p2pwatch.domain.identifiers import Channel, Keyword
from p2pwatch.domain.search.answer import SearchAnswer

REPORTED_FILENAME = "Keroro 062.avi"
_BUDGET = timedelta(seconds=30)


async def _search(client: SearchClient, *, channel: Channel) -> SearchAnswer:
    return await client.search(
        Keyword("keroro"), channel=channel, budget_seconds=_BUDGET.total_seconds()
    )


class SearchClientContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def search_client(self) -> SearchClient:
        """A client whose every search ends at once, reporting one file, ``REPORTED_FILENAME``."""

    @pytest.fixture
    @abstractmethod
    def search_clock(self) -> MonotonicClock:
        """The clock ``endless_search_client`` waits on."""

    @pytest.fixture
    @abstractmethod
    def endless_search_client(self) -> SearchClient:
        """A client built anew whose searches never signal their end."""

    @pytest.fixture
    @abstractmethod
    def unreachable_search_client(self) -> SearchClient:
        """A client whose API does not answer."""

    @pytest.fixture
    @abstractmethod
    def refusing_search_client(self) -> SearchClient:
        """A client that refuses every search."""

    async def test_a_search_on_each_of_its_channels_returns_the_files_its_client_reported(
        self, search_client: SearchClient
    ) -> None:
        channels = search_client.channels()

        answers = [await _search(search_client, channel=channel) for channel in channels]

        assert channels
        assert [[found.filename for found in answer.reported_files] for answer in answers] == [
            [REPORTED_FILENAME] for _ in channels
        ]

    async def test_a_search_never_ended_returns_within_its_budget(
        self, *, search_clock: MonotonicClock, endless_search_client: SearchClient
    ) -> None:
        for channel in endless_search_client.channels():
            started_at = search_clock.now()

            await _search(endless_search_client, channel=channel)

            assert search_clock.now() - started_at <= _BUDGET

    async def test_a_search_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_search_client: SearchClient
    ) -> None:
        for channel in unreachable_search_client.channels():
            with pytest.raises(ClientUnreachableError):
                await _search(unreachable_search_client, channel=channel)

    async def test_a_search_its_client_refuses_raises_search_failed(
        self, refusing_search_client: SearchClient
    ) -> None:
        for channel in refusing_search_client.channels():
            with pytest.raises(SearchFailedError):
                await _search(refusing_search_client, channel=channel)
