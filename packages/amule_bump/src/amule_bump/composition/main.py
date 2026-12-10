"""``python -m amule_bump``'s entry: parses the command line, then builds and runs the subcommand
it names."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import assert_never
from urllib.request import OpenerDirector, build_opener

from amule_bump.adapters.driven.filesystem_dockerfile_store import FilesystemDockerfileStore
from amule_bump.adapters.driven.filesystem_pull_request_drafter import (
    FilesystemPullRequestDrafter,
)
from amule_bump.adapters.driven.github_actions_bump_announcer import GithubActionsBumpAnnouncer
from amule_bump.adapters.driven.github_upstream_client import GithubUpstreamClient
from amule_bump.adapters.driven.terminal_bump_announcer import TerminalBumpAnnouncer
from amule_bump.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    BumpArguments,
)
from amule_bump.application.services.bump_amule_service import BumpAmuleService
from amule_bump.domain.upstream import UPSTREAM

_CHANGELOG_WIDTH_CHARACTERS = 100
_GITHUB_API_URL = "https://api.github.com"
_GITHUB_TIMEOUT_SECONDS = 30


def main(
    argv: Sequence[str], *, env: Mapping[str, str], cwd: Path, temporary_directory: Path
) -> int:
    """Runs the subcommand ``argv`` names in the environment ``env``, a relative path under
    ``cwd``, the PR body by default in ``temporary_directory``."""
    command_line = ArgparseCommandLine(cwd=cwd, temporary_directory=temporary_directory)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case BumpArguments():
            return command_line.bump(
                arguments,
                bump_amule_use_case=build_bump_amule_service(
                    env=env,
                    github_api_url=_GITHUB_API_URL,
                    url_opener=build_opener(),  # the environment's proxies, wanted for GitHub
                ),
            )
        case _:
            assert_never(arguments)  # pragma: no cover


def build_bump_amule_service(
    *, env: Mapping[str, str], github_api_url: str, url_opener: OpenerDirector
) -> BumpAmuleService:
    """The bump run in the environment ``env``, GitHub at ``github_api_url`` by ``url_opener``."""
    dockerfile_store = FilesystemDockerfileStore()
    github_output = env.get("GITHUB_OUTPUT")
    return BumpAmuleService(
        upstream_client=GithubUpstreamClient(
            github_api_url,
            full_name=UPSTREAM,
            token=env.get("GH_TOKEN"),
            url_opener=url_opener,
            timeout_seconds=_GITHUB_TIMEOUT_SECONDS,
        ),
        dockerfile_reader=dockerfile_store,
        dockerfile_writer=dockerfile_store,
        pull_request_drafter=FilesystemPullRequestDrafter(),
        bump_announcer=(
            GithubActionsBumpAnnouncer(Path(github_output))
            if github_output
            else TerminalBumpAnnouncer()
        ),
        changelog_width_characters=_CHANGELOG_WIDTH_CHARACTERS,
    )
