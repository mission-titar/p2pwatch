from typing import Protocol

from p2pwatch_amule.application.ports.driving.check_api_health_use_case import CheckApiHealthUseCase


class CheckCallback(Protocol):
    def __call__(self) -> None: ...


class FakeCheckApiHealthUseCase(CheckApiHealthUseCase):
    """Returns ``is_healthy``, after calling ``on_check``, counting its checks."""

    def __init__(self) -> None:
        self.is_healthy = True
        self.checks = 0
        self.on_check: CheckCallback = lambda: None

    def check_api_health(self) -> bool:
        self.on_check()
        self.checks += 1
        return self.is_healthy
