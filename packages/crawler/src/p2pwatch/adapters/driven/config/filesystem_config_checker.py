"""``ConfigChecker`` over the reads of ``crawler_config``: each file read as the crawl reads it."""

from collections.abc import Mapping
from pathlib import Path, PurePath

from p2pwatch.adapters.driven.config.crawler_config import (
    problems_kept_in,
    read_crawler_config,
    read_matcher_config,
    read_targets,
)
from p2pwatch.application.ports.driven.config_checker import ConfigChecker
from p2pwatch.domain.config_problem import ConfigProblem


class FilesystemConfigChecker(ConfigChecker):
    """Reads each file, ``crawler.yml``'s ``${NAME}`` resolved from ``env``, and keeps nothing."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env

    def check_crawler_config(self, config_path: PurePath) -> tuple[ConfigProblem, ...]:
        problems: list[ConfigProblem] = []
        with problems_kept_in(problems):
            read_crawler_config(Path(config_path), env=self._env)
        return tuple(problems)

    def check_targets(self, targets_path: PurePath) -> tuple[ConfigProblem, ...]:
        problems: list[ConfigProblem] = []
        with problems_kept_in(problems):
            read_targets(Path(targets_path))
        return tuple(problems)

    def check_matcher_config(self, matcher_path: PurePath) -> tuple[ConfigProblem, ...]:
        problems: list[ConfigProblem] = []
        with problems_kept_in(problems):
            read_matcher_config(Path(matcher_path))
        return tuple(problems)
