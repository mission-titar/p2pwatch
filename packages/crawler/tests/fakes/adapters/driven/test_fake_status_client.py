import pytest

from p2pwatch.domain.client_errors import ClientAuthError, ClientUnreachableError, ReadRejectedError
from p2pwatch.domain.status_reading import ClientStatus
from tests.contracts.application.ports.driven.status_client_contract import (
    REPORTED_VERSION,
    StatusClientContract,
)
from tests.fakes.adapters.driven.fake_status_client import FakeStatusClient


class TestFakeStatusClient(StatusClientContract):
    @pytest.fixture
    def status_client(self) -> FakeStatusClient:
        return FakeStatusClient([ClientStatus(version=REPORTED_VERSION, channels=())])

    @pytest.fixture
    def unreachable_status_client(self) -> FakeStatusClient:
        return FakeStatusClient([ClientUnreachableError("down")])

    @pytest.fixture
    def refusing_status_client(self) -> FakeStatusClient:
        return FakeStatusClient([ReadRejectedError("refused")])

    @pytest.fixture
    def credentials_refusing_status_client(self) -> FakeStatusClient:
        return FakeStatusClient([ClientAuthError("password refused")])
