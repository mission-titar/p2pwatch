"""``CheckLogicFreeUseCase``: checks templates hold no logic."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import PurePath

from template_checks.domain.logic_constructs import LogicConstruct


@dataclass(kw_only=True, frozen=True)
class LogicFreeReport:
    """Each logic construct a directory's templates hold."""

    problems: tuple[LogicConstruct, ...]


class CheckLogicFreeUseCase(ABC):
    """Checks a directory's templates only read the values their view models computed."""

    @abstractmethod
    def check_logic_free(self, templates_directory: PurePath) -> LogicFreeReport:
        """The logic constructs of the templates under *templates_directory*, in path order."""
