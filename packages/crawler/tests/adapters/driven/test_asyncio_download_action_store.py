import pytest

from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from tests.contracts.application.ports.driven.download_action_store_contract import (
    DownloadActionStoreContract,
)


class TestAsyncioDownloadActionStore(DownloadActionStoreContract):
    @pytest.fixture
    def download_action_store(self) -> AsyncioDownloadActionStore:
        return AsyncioDownloadActionStore()

    @pytest.fixture
    def writer(
        self, download_action_store: AsyncioDownloadActionStore
    ) -> AsyncioDownloadActionStore:
        return download_action_store

    @pytest.fixture
    def reader(
        self, download_action_store: AsyncioDownloadActionStore
    ) -> AsyncioDownloadActionStore:
        return download_action_store
