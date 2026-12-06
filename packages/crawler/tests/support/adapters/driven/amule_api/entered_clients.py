"""Pytest fixture: each aMule client a test asks for, entered by its ``async with``."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from typing import Protocol

import pytest_asyncio

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient


class EnterClient(Protocol):
    async def __call__(self, client: AmuleApiClient, /) -> AmuleApiClient: ...


@pytest_asyncio.fixture
async def enter() -> AsyncIterator[EnterClient]:
    """Enters each client it is given, which it returns; each exits at the test's end."""
    async with AsyncExitStack() as clients:
        yield clients.enter_async_context
