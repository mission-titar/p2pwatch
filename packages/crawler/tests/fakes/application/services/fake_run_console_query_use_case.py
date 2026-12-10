from dataclasses import dataclass

from p2pwatch.application.ports.driving.run_console_query_use_case import (
    ConsoleQueryRun,
    RunConsoleQueryUseCase,
)
from p2pwatch.domain.console_query import ConsoleDatabase


@dataclass(kw_only=True, frozen=True)
class RunConsoleQueryCall:
    """The arguments of one ``run_console_query`` call."""

    database: ConsoleDatabase
    sql: str


class FakeRunConsoleQueryUseCase(RunConsoleQueryUseCase):
    """Answers any query with the run it is given, and keeps each call's arguments."""

    def __init__(self, console_query_run: ConsoleQueryRun) -> None:
        self._console_query_run = console_query_run
        self.calls: list[RunConsoleQueryCall] = []

    def run_console_query(self, database: ConsoleDatabase, *, sql: str) -> ConsoleQueryRun:
        self.calls.append(RunConsoleQueryCall(database=database, sql=sql))
        return self._console_query_run
