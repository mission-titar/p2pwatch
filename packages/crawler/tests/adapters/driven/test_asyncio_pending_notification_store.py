import pytest

from p2pwatch.adapters.driven.asyncio_pending_notification_store import (
    AsyncioPendingNotificationStore,
)
from tests.contracts.application.ports.driven.pending_notification_store_contract import (
    PendingNotificationStoreContract,
)


class TestAsyncioPendingNotificationStore(PendingNotificationStoreContract):
    @pytest.fixture
    def pending_notification_store(self) -> AsyncioPendingNotificationStore:
        return AsyncioPendingNotificationStore()

    @pytest.fixture
    def writer(
        self, pending_notification_store: AsyncioPendingNotificationStore
    ) -> AsyncioPendingNotificationStore:
        return pending_notification_store

    @pytest.fixture
    def reader(
        self, pending_notification_store: AsyncioPendingNotificationStore
    ) -> AsyncioPendingNotificationStore:
        return pending_notification_store
