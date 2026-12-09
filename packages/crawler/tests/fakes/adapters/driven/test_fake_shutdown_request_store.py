import pytest

from tests.contracts.application.ports.driven.shutdown_request_store_contract import (
    ShutdownRequestStoreContract,
)
from tests.fakes.adapters.driven.fake_shutdown_request_store import FakeShutdownRequestStore


class TestFakeShutdownRequestStore(ShutdownRequestStoreContract):
    @pytest.fixture
    def shutdown_request_store(self) -> FakeShutdownRequestStore:
        return FakeShutdownRequestStore()

    @pytest.fixture
    def writer(self, shutdown_request_store: FakeShutdownRequestStore) -> FakeShutdownRequestStore:
        return shutdown_request_store

    @pytest.fixture
    def reader(self, shutdown_request_store: FakeShutdownRequestStore) -> FakeShutdownRequestStore:
        return shutdown_request_store
