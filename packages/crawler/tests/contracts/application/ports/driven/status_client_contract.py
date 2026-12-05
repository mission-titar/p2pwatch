"""The promise of the ``StatusClient`` port: an outage, a refusal or our credentials refused raises
its client error, never an error that would read as a bug."""

from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.status_client import StatusClient
from p2pwatch.domain.client_errors import ClientAuthError, ClientUnreachableError, ReadRejectedError

REPORTED_VERSION = "3.0.1"


class StatusClientContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def status_client(self) -> StatusClient:
        """A client that answers, reporting its version, ``REPORTED_VERSION``."""

    @pytest.fixture
    @abstractmethod
    def unreachable_status_client(self) -> StatusClient:
        """A client whose API does not answer."""

    @pytest.fixture
    @abstractmethod
    def refusing_status_client(self) -> StatusClient:
        """A client that refuses the read of its status."""

    @pytest.fixture
    @abstractmethod
    def credentials_refusing_status_client(self) -> StatusClient:
        """A client that refuses our credentials."""

    async def test_a_client_that_answers_returns_its_status(
        self, status_client: StatusClient
    ) -> None:
        assert (await status_client.status()).version == REPORTED_VERSION

    async def test_a_status_read_on_a_client_that_does_not_answer_raises_client_unreachable(
        self, unreachable_status_client: StatusClient
    ) -> None:
        with pytest.raises(ClientUnreachableError):
            await unreachable_status_client.status()

    async def test_a_status_read_its_client_refuses_raises_read_rejected(
        self, refusing_status_client: StatusClient
    ) -> None:
        with pytest.raises(ReadRejectedError):
            await refusing_status_client.status()

    async def test_our_credentials_refused_raise_client_auth(
        self, credentials_refusing_status_client: StatusClient
    ) -> None:
        with pytest.raises(ClientAuthError):
            await credentials_refusing_status_client.status()
