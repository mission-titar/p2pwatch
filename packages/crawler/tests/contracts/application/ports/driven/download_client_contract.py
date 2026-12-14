"""The promise of the ``DownloadClient`` port: an outage or a refusal raises its client error,
never an error that would read as a bug."""

from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.download_client import DownloadClient
from p2pwatch.domain.client_errors import (
    ClientUnreachableError,
    DownloadRejectedError,
    ReadRejectedError,
)
from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.states import WaitingReason
from p2pwatch.domain.file_key import FileKey, Network

RUNNING = FileKey(network=Network.ED2K, native_id="1f" * 16)
COMPLETED = FileKey(network=Network.ED2K, native_id="2e" * 16)
STOPPED = FileKey(network=Network.ED2K, native_id="3d" * 16)
_REQUESTED = DownloadRequest(
    file=FileKey(network=Network.ED2K, native_id="8b54a3c20fae9e4b9f7e0c2c8c01b6b1"),
    filename="Keroro 062.avi",
    size_bytes=367_185_920,
)


class DownloadClientContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def download_client(self) -> DownloadClient:
        """A client that queues every file requested, cancels every download it runs, and knows
        two downloads: ``RUNNING``'s, running, and ``COMPLETED``'s, completed."""

    @pytest.fixture
    @abstractmethod
    def stopped_download_client(self) -> DownloadClient:
        """A client that knows one download, ``STOPPED``'s, stopped."""

    @pytest.fixture
    @abstractmethod
    def unreachable_download_client(self) -> DownloadClient:
        """A client whose API does not answer."""

    @pytest.fixture
    @abstractmethod
    def refusing_download_client(self) -> DownloadClient:
        """A client that refuses every file requested, every read of its downloads, and the cancel
        and the resume of ``RUNNING``'s."""

    @abstractmethod
    def queued(self) -> list[FileKey]:
        """The files ``download_client`` queued, as its client shows them."""

    async def test_a_file_requested_is_queued(self, download_client: DownloadClient) -> None:
        await download_client.start(_REQUESTED)

        assert self.queued() == [_REQUESTED.file]

    async def test_the_downloads_are_every_one_the_client_knows_completed_ones_included(
        self, download_client: DownloadClient
    ) -> None:
        downloads = await download_client.downloads()

        assert {status.file: status.completed for status in downloads} == {
            RUNNING: False,
            COMPLETED: True,
        }

    async def test_a_start_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_download_client: DownloadClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_download_client.start(_REQUESTED)

    async def test_a_downloads_read_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_download_client: DownloadClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_download_client.downloads()

    async def test_a_file_its_client_refuses_raises_download_rejected(
        self, refusing_download_client: DownloadClient
    ) -> None:
        with pytest.raises(DownloadRejectedError):
            await refusing_download_client.start(_REQUESTED)

    async def test_a_downloads_read_its_client_refuses_raises_read_rejected(
        self, refusing_download_client: DownloadClient
    ) -> None:
        with pytest.raises(ReadRejectedError):
            await refusing_download_client.downloads()

    async def test_a_download_cancelled_is_listed_no_more(
        self, download_client: DownloadClient
    ) -> None:
        await download_client.cancel(RUNNING)

        assert [status.file for status in await download_client.downloads()] == [COMPLETED]

    async def test_a_cancel_of_a_file_the_client_does_not_know_changes_nothing(
        self, download_client: DownloadClient
    ) -> None:
        await download_client.cancel(_REQUESTED.file)

        assert {status.file for status in await download_client.downloads()} == {
            RUNNING,
            COMPLETED,
        }

    async def test_a_cancel_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_download_client: DownloadClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_download_client.cancel(RUNNING)

    async def test_a_cancel_its_client_refuses_raises_download_rejected(
        self, refusing_download_client: DownloadClient
    ) -> None:
        with pytest.raises(DownloadRejectedError):
            await refusing_download_client.cancel(RUNNING)

    async def test_a_download_stopped_then_resumed_is_listed_no_longer_stopped(
        self, stopped_download_client: DownloadClient
    ) -> None:
        await stopped_download_client.resume(STOPPED)

        [resumed] = await stopped_download_client.downloads()
        assert (resumed.file, resumed.waiting_reason is WaitingReason.STOPPED) == (STOPPED, False)

    async def test_a_resume_of_a_file_the_client_does_not_know_changes_nothing(
        self, download_client: DownloadClient
    ) -> None:
        await download_client.resume(_REQUESTED.file)

        assert {status.file for status in await download_client.downloads()} == {
            RUNNING,
            COMPLETED,
        }

    async def test_a_resume_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_download_client: DownloadClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_download_client.resume(RUNNING)

    async def test_a_resume_its_client_refuses_raises_download_rejected(
        self, refusing_download_client: DownloadClient
    ) -> None:
        with pytest.raises(DownloadRejectedError):
            await refusing_download_client.resume(RUNNING)
