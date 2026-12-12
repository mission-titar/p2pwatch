"""Reads the three config files into the domain's objects."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from p2pwatch.adapters.driven.config.crawler_config_schema import crawler_config_from_document
from p2pwatch.adapters.driven.config.interpolation import interpolate_document
from p2pwatch.adapters.driven.config.matcher_config_schema import matcher_config_from_document
from p2pwatch.adapters.driven.config.targets_schema import targets_from_document
from p2pwatch.adapters.driven.config.yaml_loader import LoadedDocument, load_yaml
from p2pwatch.domain.broken_input_error import BrokenInputError
from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.crawler_config import CrawlerConfig, LoadedConfig
from p2pwatch.domain.invalid_config import InvalidConfigError
from p2pwatch.domain.matching.config import MatcherConfig
from p2pwatch.domain.matching.models import TargetSegment


def load_config(
    config_path: Path, *, targets_path: Path, matcher_path: Path, env: Mapping[str, str]
) -> LoadedConfig:
    """Loads ``crawler.yml``, ``targets.yml`` and ``matcher.yml``; ``InvalidConfigError`` with
    every problem of the three files, which refuses the crawl."""
    problems: list[ConfigProblem] = []
    crawler_config: CrawlerConfig | None = None
    targets: tuple[TargetSegment, ...] | None = None
    matcher_config: MatcherConfig | None = None
    with problems_kept_in(problems):
        crawler_config = read_crawler_config(config_path, env=env)
    with problems_kept_in(problems):
        targets = read_targets(targets_path)
    with problems_kept_in(problems):
        matcher_config = read_matcher_config(matcher_path)
    if crawler_config is None or targets is None or matcher_config is None:
        raise InvalidConfigError(tuple(problems))
    return LoadedConfig(
        crawler_config=crawler_config, targets=targets, matcher_config=matcher_config
    )


def read_crawler_config(config_path: Path, *, env: Mapping[str, str]) -> CrawlerConfig:
    """``crawler.yml`` parsed, its ``${NAME}`` resolved from ``env``; ``InvalidConfigError`` with
    every key written twice, every unset variable and the parse's problems."""
    loaded = _document_of(config_path)
    interpolated = interpolate_document(loaded.document, env=env, file_path=config_path)
    with _refused_with(
        (*loaded.problems, *interpolated.problems),
        # A variable left unset is refused by its key's type too: setting it fixes both.
        superseded_keys=frozenset(problem.key for problem in interpolated.problems),
    ):
        return crawler_config_from_document(interpolated.document, file_path=config_path)


def read_targets(targets_path: Path) -> tuple[TargetSegment, ...]:
    """``targets.yml`` parsed; ``InvalidConfigError`` with every key written twice and the parse's
    problems."""
    loaded = _document_of(targets_path)
    with _refused_with(loaded.problems):
        return targets_from_document(loaded.document, file_path=targets_path)


def read_matcher_config(matcher_path: Path) -> MatcherConfig:
    """``matcher.yml`` parsed; ``InvalidConfigError`` with every key written twice and the parse's
    problems."""
    loaded = _document_of(matcher_path)
    with _refused_with(loaded.problems):
        return matcher_config_from_document(loaded.document, file_path=matcher_path)


@contextmanager
def problems_kept_in(problems: list[ConfigProblem]) -> Iterator[None]:
    """Appends the problems of an ``InvalidConfigError`` its block raises to ``problems``, which
    it keeps from escaping."""
    try:
        yield
    except InvalidConfigError as error:
        problems.extend(error.problems)


@contextmanager
def _refused_with(
    problems: tuple[ConfigProblem, ...], *, superseded_keys: frozenset[str | None] = frozenset()
) -> Iterator[None]:
    """``InvalidConfigError`` with ``problems`` then those its block raises but those at
    ``superseded_keys``, when either holds one."""
    try:
        yield
    except InvalidConfigError as error:
        kept = (problem for problem in error.problems if problem.key not in superseded_keys)
        raise InvalidConfigError((*problems, *kept)) from error
    if problems:
        raise InvalidConfigError(problems)


def _document_of(file_path: Path) -> LoadedDocument:
    """The YAML document of ``file_path``; ``InvalidConfigError`` when it cannot be read."""
    try:
        return load_yaml(file_path)
    except BrokenInputError as error:
        raise _one_problem(file_path, message=error.reason) from error


def _one_problem(file_path: Path, *, message: str) -> InvalidConfigError:
    return InvalidConfigError((ConfigProblem(file_path=file_path, key=None, message=message),))
