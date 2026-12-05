from random import Random

import pytest

from p2pwatch.domain.client_errors import ClientUnreachableError, ReadRejectedError
from p2pwatch.domain.source import SourceRole
from tests.contracts.application.ports.driven.source_client_contract import (
    DOWNLOADED,
    SOURCE_NAME,
    SourceClientContract,
)
from tests.fakes.adapters.driven.fake_source_client import FakeSourceClient
from tests.support.domain.source import draw_source_key, draw_source_reading


class TestFakeSourceClient(SourceClientContract):
    @pytest.fixture
    def source_client(self, randomness: Random) -> FakeSourceClient:
        reading = draw_source_reading(
            randomness,
            source=draw_source_key(randomness),
            role=SourceRole.SENDING,
            source_name=SOURCE_NAME,
        )
        return FakeSourceClient(readings={DOWNLOADED.native_id: (reading,)})

    @pytest.fixture
    def unreachable_source_client(self) -> FakeSourceClient:
        return FakeSourceClient(source_failures=[ClientUnreachableError("down")])

    @pytest.fixture
    def refusing_source_client(self) -> FakeSourceClient:
        return FakeSourceClient(source_failures=[ReadRejectedError("refused")])
