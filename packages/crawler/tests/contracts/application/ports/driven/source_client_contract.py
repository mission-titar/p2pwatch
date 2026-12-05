"""The promise of the ``SourceClient`` port: an outage or a refusal raises its client error, never
an error that would read as a bug."""

from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.source_client import SourceClient
from p2pwatch.domain.client_errors import ClientUnreachableError, ReadRejectedError
from p2pwatch.domain.file_key import FileKey, Network

DOWNLOADED = FileKey(network=Network.ED2K, native_id="8b54a3c20fae9e4b9f7e0c2c8c01b6b1")
SOURCE_NAME = "peer 1"
_LEFT = FileKey(network=Network.ED2K, native_id="2e" * 16)


class SourceClientContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def source_client(self) -> SourceClient:
        """A client whose one download, ``DOWNLOADED``'s, has one source, ``SOURCE_NAME``."""

    @pytest.fixture
    @abstractmethod
    def unreachable_source_client(self) -> SourceClient:
        """A client whose API does not answer."""

    @pytest.fixture
    @abstractmethod
    def refusing_source_client(self) -> SourceClient:
        """A client that refuses every read of its downloads' sources."""

    async def test_the_sources_of_a_download_are_read(self, source_client: SourceClient) -> None:
        sources = await source_client.sources(DOWNLOADED)

        assert [source.source_name for source in sources] == [SOURCE_NAME]

    async def test_a_download_that_left_has_no_source(self, source_client: SourceClient) -> None:
        assert await source_client.sources(_LEFT) == ()

    async def test_a_sources_read_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_source_client: SourceClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_source_client.sources(DOWNLOADED)

    async def test_a_sources_read_its_client_refuses_raises_read_rejected(
        self, refusing_source_client: SourceClient
    ) -> None:
        with pytest.raises(ReadRejectedError):
            await refusing_source_client.sources(DOWNLOADED)
