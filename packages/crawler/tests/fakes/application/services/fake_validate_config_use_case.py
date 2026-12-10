from pathlib import PurePath
from typing import Protocol

from p2pwatch.application.ports.driving.validate_config_use_case import (
    ConfigReport,
    ValidateConfigUseCase,
)

_NO_PROBLEM = ConfigReport(problems=())


class ValidationCallback(Protocol):
    def __call__(self) -> None: ...


class FakeValidateConfigUseCase(ValidateConfigUseCase):
    """Records the paths of each validation, after calling ``on_validation``, and returns
    ``config_report``."""

    def __init__(self, config_report: ConfigReport = _NO_PROBLEM) -> None:
        self.validated_paths: list[tuple[PurePath, PurePath, PurePath]] = []
        self.on_validation: ValidationCallback = lambda: None
        self._config_report = config_report

    def validate_config(
        self, *, config_path: PurePath, targets_path: PurePath, matcher_path: PurePath
    ) -> ConfigReport:
        self.on_validation()
        self.validated_paths.append((config_path, targets_path, matcher_path))
        return self._config_report
