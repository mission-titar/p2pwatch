from dataclasses import replace
from random import Random

import pytest

from p2pwatch.domain.client_errors import (
    ClientUnreachableError,
    DownloadRejectedError,
    ReadRejectedError,
)
from p2pwatch.domain.download.states import WaitingReason
from p2pwatch.domain.file_key import FileKey
from tests.contracts.application.ports.driven.download_client_contract import (
    COMPLETED,
    RUNNING,
    STOPPED,
    DownloadClientContract,
)
from tests.fakes.adapters.driven.fake_download_client import FakeDownloadClient
from tests.support.domain.download.status import draw_download_status


class TestFakeDownloadClient(DownloadClientContract):
    @pytest.fixture
    def download_client(self, randomness: Random) -> FakeDownloadClient:
        running = draw_download_status(randomness, file=RUNNING, waiting_reason=None)
        completed = replace(
            draw_download_status(randomness, file=COMPLETED, waiting_reason=None), completed=True
        )
        self._download_client = FakeDownloadClient(listed=[(running, completed)])
        return self._download_client

    @pytest.fixture
    def stopped_download_client(self, randomness: Random) -> FakeDownloadClient:
        waiting_reason = WaitingReason.STOPPED
        stopped = draw_download_status(randomness, file=STOPPED, waiting_reason=waiting_reason)
        return FakeDownloadClient(listed=[(stopped,)])

    @pytest.fixture
    def unreachable_download_client(self) -> FakeDownloadClient:
        unreachable = ClientUnreachableError("down")
        return FakeDownloadClient(
            list_failures=[unreachable],
            start_failures=[unreachable],
            cancel_failures=[unreachable],
            resume_failures=[unreachable],
        )

    @pytest.fixture
    def refusing_download_client(self) -> FakeDownloadClient:
        return FakeDownloadClient(
            list_failures=[ReadRejectedError("refused")],
            start_failures=[DownloadRejectedError("refused")],
            cancel_failures=[DownloadRejectedError("refused")],
            resume_failures=[DownloadRejectedError("refused")],
        )

    def queued(self) -> list[FileKey]:
        return [request.file for request in self._download_client.started]
