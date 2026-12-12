"""The promise of the ``FreeSpaceMeter`` port."""

from abc import ABC, abstractmethod
from pathlib import PurePath

import pytest

from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter
from p2pwatch.domain.inaccessible_path_error import InaccessiblePathError


class FreeSpaceMeterContract(ABC):
    @pytest.fixture
    @abstractmethod
    def free_space_meter(self) -> FreeSpaceMeter:
        """The meter under test."""

    @pytest.fixture
    @abstractmethod
    def directory(self) -> PurePath:
        """A directory that exists."""

    @pytest.fixture
    @abstractmethod
    def inaccessible_directory(self) -> PurePath:
        """A directory the filesystem refuses to examine."""

    def test_the_free_bytes_are_a_count(
        self, *, free_space_meter: FreeSpaceMeter, directory: PurePath
    ) -> None:
        assert free_space_meter.free_bytes(directory) >= 0

    def test_a_directory_it_cannot_examine_raises_inaccessible_path_error(
        self, *, free_space_meter: FreeSpaceMeter, inaccessible_directory: PurePath
    ) -> None:
        with pytest.raises(InaccessiblePathError):
            free_space_meter.free_bytes(inaccessible_directory)
