from typing import Protocol

from p2pwatch.application.ports.driving.check_health_use_case import CheckHealthUseCase


class CheckCallback(Protocol):
    def __call__(self) -> None: ...


class FakeCheckHealthUseCase(CheckHealthUseCase):
    """Returns ``is_healthy``, after calling ``on_check``, counting its checks."""

    def __init__(self, *, is_healthy: bool = True) -> None:
        self.is_healthy = is_healthy
        self.checks = 0
        self.on_check: CheckCallback = lambda: None

    def check_health(self) -> bool:
        self.on_check()
        self.checks += 1
        return self.is_healthy
