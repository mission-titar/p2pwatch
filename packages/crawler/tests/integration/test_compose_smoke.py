"""e2e smoke of the ASSEMBLED docker compose stack, without VPN.

Dedicated run: ( cd packages/crawler && uv run pytest -m compose_integration --no-cov )
Docker + docker compose v2 required. Brings up the TWO services of tests/smoke/compose.yaml,
the core `p2pwatch` and the aMule container `ed2k`, and asserts the WIRING, NO real download
(amuled has neither an eD2k server nor a VPN):
  1. `docker compose build` succeeds (both images build).
  2. both containers run and turn `healthy`, the core reaches amuleapi at `ed2k:4711` and
     shows its first reading of `amuled` on the dashboard, and writes data/ as PUID.
  3. deploy/'s layout renders with `docker compose config`, in both variants.
  4. port-sync stays down with PORT_SYNC unset; started against a stand-in for gluetun, it
     sets amuled's ports live through amuleapi only when the forwarded port moved.
  5. amuled or port-sync dying unasked stops `ed2k`; `s6-svc -d` and `docker compose stop` do
     not; `ed2k` turns `unhealthy` without amuleapi.
  6. the core stopped by `docker compose stop`, `ed2k` answering or frozen, or by the webui's
     restart, exits 0 within its budget.
  7. on the fault stack, the smoke stack under tests/faults/compose.yaml, gotify receives the
     alert and the end of amuled stopped then started, of a destination refusing our sends, and of
     the download disk filled past its floor then freed.
Tear-down: `docker compose down -v` plus the throwaway state directory, in a finally.
The suite refuses to run as root: a PUID of 0 would make the ownership check pass on a root file.

The suite needs an engine whose bind mounts are REAL KERNEL MOUNTS. Under Docker Desktop on
Linux the state lives in the Desktop VM's mediated mount, which does not keep SQLite's `-shm`
coherent between processes: the crawler stamps a completion its own connection sees and no other
process ever does, so `test_a_file_amuled_shares_is_recorded_completed` fails there and only
there. `DOCKER_CONTEXT` and `DOCKER_HOST` are forwarded to the CLI (`_docker_env`) precisely so
the run can be pointed at another engine.

Mechanics established EMPIRICALLY (compose v5, Docker 29):
  * The compose file's relative paths are resolved against the project-directory. We PIN it
    explicitly to `_REPOSITORY_ROOT` via `--project-directory` (cf. `_run`): `./tests/smoke/...` and
    `context: .` resolve deterministically, without depending on the default (cwd vs the `-f`
    file's directory). The `subprocess.run` calls also run `cwd=_REPOSITORY_ROOT`.
  * State lives in BIND MOUNTS under `SMOKE_STATE`, like the real stacks: named volumes are
    gone. The test creates the three subdirectories as the invoking user and passes its own
    uid/gid as PUID/PGID, so the smoke exercises the real ownership path: the aMule container's
    root PID 1 chowns its mount points, then drops to the `amule` user, and the core runs as
    `user: PUID:PGID` from the start. A regression on that path shows up as
    `unable to open database file`.
  * The aMule image hard-requires PUID, PGID, AMULE_EC_PASSWORD and AMULE_API_PASSWORD: without
    them its boot step exits 1 and the container dies. They are supplied on every compose call,
    since the file is re-parsed each time (and each has a `:?` guard).
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
import tomllib
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

from p2pwatch.composition.process_composer import LAST_RESORT_MARGIN_SECONDS

pytestmark = pytest.mark.compose_integration

_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
_SMOKE = _REPOSITORY_ROOT / "tests/smoke/compose.yaml"

_CORE = "p2pwatch"
_AMULE = "ed2k"

# In CI, the build step pre-builds the image and passes IMAGE_TAG; the smoke then consumes it
# WITHOUT a rebuild. Locally (IMAGE_TAG absent) we rebuild via compose, as before.
_IMAGE_TAG = os.environ.get("IMAGE_TAG")
_USES_PREBUILT = _IMAGE_TAG is not None
_BUILD_FLAGS: tuple[str, ...] = () if _USES_PREBUILT else ("--build",)

_DEPLOY = _REPOSITORY_ROOT / "deploy"
# The include line an operator edits to switch variant.
_DIRECT_INCLUDE = "ed2k/direct.compose.yml"
_VARIANTS = ("direct", "vpn")

# Isolated project (unique prefix per run) so we NEVER touch a real stack on the host.
_PROJECT = f"emule_smoke_{uuid.uuid4().hex[:8]}"

# Throwaway bind-mount root, named after the project so two runs never share it. Computed, not
# created, at import time: this module is collected by every gate run, and only the fixture
# below (which runs when the suite is actually selected) touches the filesystem.
_STATE_DIRECTORY = Path(tempfile.gettempdir()) / _PROJECT
_STATE_SUBDIRECTORIES = ("amule", "data", "downloads")

_EC_PASSWORD = "smoke-ec-password"
_API_PASSWORD = "smoke-api-password"

# Everything the smoke stack interpolates. PUID/PGID are OURS on purpose: the bind mounts must
# stay readable from the host, which is the whole reason named volumes were dropped.
_SMOKE_ENV = {
    "PUID": str(os.getuid()),
    "PGID": str(os.getgid()),
    "AMULE_EC_PASSWORD": _EC_PASSWORD,
    "AMULE_API_PASSWORD": _API_PASSWORD,
    "SMOKE_STATE": str(_STATE_DIRECTORY),
}

# The `.env` the render test writes beside its copy of compose.yml, and ONLY there. Values no
# default could produce, so a PUID that renders proves it came from this file.
_RENDER_DOTENV = {
    "PUID": "4242",
    "PGID": "4343",
    "AMULE_EC_PASSWORD": "render-ec-password",
    "AMULE_API_PASSWORD": "x",
    "WIREGUARD_PRIVATE_KEY": "x",
    "VPN_PORT_FORWARDING": "yes",
}

# The ONLY two variables of the caller's environment the docker CLI is allowed to see. They pick
# WHICH daemon answers, they change nothing about what the suite does, and without them the suite
# is unpointable at anything but the machine's default context - which on a host running Docker
# Desktop is the Desktop VM, whose mediated bind mounts break this suite (see the module docstring).
# CI sets neither, so CI behaviour is unchanged. Everything else stays stripped: the sanitised
# environment is what keeps the smoke reproducible.
_DAEMON_SELECTORS = ("DOCKER_CONTEXT", "DOCKER_HOST")


def _docker_env(caller_env: Mapping[str, str], *extra: Mapping[str, str]) -> dict[str, str]:
    """The environment handed to a `docker` subprocess: the caller's PATH, the stubs, the
    caller's daemon selectors."""
    env = {"PATH": caller_env.get("PATH", "/usr/bin:/bin")}
    for mapping in extra:
        env.update(mapping)
    for name in _DAEMON_SELECTORS:
        selector = caller_env.get(name)
        if selector is not None:
            env[name] = selector
    return env


def _run(
    *args: str,
    files: tuple[Path, ...],
    timeout: float,
    caller_env: Mapping[str, str] = os.environ,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `docker compose -p <project> -f ... <args>` from the repo root (cwd), `env` added to
    what the stacks interpolate."""
    file_flags: list[str] = []
    for path in files:
        file_flags += ["-f", str(path)]
    command = [
        "docker",
        "compose",
        "-p",
        _PROJECT,
        "--project-directory",
        str(_REPOSITORY_ROOT),
        *file_flags,
        *args,
    ]
    return subprocess.run(
        command,
        cwd=_REPOSITORY_ROOT,
        env=_docker_env(
            caller_env,
            _SMOKE_ENV,
            {"IMAGE_TAG": _IMAGE_TAG} if _IMAGE_TAG is not None else {},
            env or {},
        ),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _down(files: tuple[Path, ...]) -> None:
    """Idempotent tear-down: removes the project's containers + volumes + orphans."""
    _run("down", "-v", "--remove-orphans", files=files, timeout=180)


def _ps_field(service: str, *, field: str, files: tuple[Path, ...]) -> str:
    """One field of the service's `ps -a --format json` entry (one JSON object per line)."""
    compose_run = _run("ps", "-a", "--format", "json", service, files=files, timeout=60)
    for line in compose_run.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        container = json.loads(line)
        if container.get("Service") == service:
            return str(container.get(field))
    return f"<absent from `ps`: {compose_run.stdout!r}>"


def _exec(service: str, *command: str, files: tuple[Path, ...]) -> str:
    """Run a command in `service`; on failure return the error AS the observed value.

    Tolerant on purpose: every caller is a readiness probe polling for an expected output, and a
    container that is not ready yet fails the exec rather than printing something wrong.
    """
    compose_run = _run("exec", "-T", service, *command, files=files, timeout=120)
    if compose_run.returncode != 0:
        return f"<rc={compose_run.returncode} {compose_run.stderr.strip()}>"
    return compose_run.stdout.strip()


class ReadinessProbe(ABC):
    @abstractmethod
    def read(self) -> str:
        """What `_wait_for` compares with its target: a state, a command's output, a failure's."""


@dataclass(frozen=True, kw_only=True)
class _PsFieldProbe(ReadinessProbe):
    """A readiness probe reading one field of the service's `ps` entry."""

    service: str
    field: str
    files: tuple[Path, ...]

    def read(self) -> str:
        return _ps_field(self.service, field=self.field, files=self.files)


@dataclass(frozen=True, kw_only=True)
class _ExecProbe(ReadinessProbe):
    """A readiness probe running a command in `service`."""

    service: str
    command: tuple[str, ...]
    files: tuple[Path, ...]

    def read(self) -> str:
        return _exec(self.service, *self.command, files=self.files)


def _wait_for(
    label: str,
    *,
    probe: ReadinessProbe,
    target: str,
    files: tuple[Path, ...],
    attempts: int = 30,
    delay: float = 2.0,
) -> None:
    """Poll `probe` until it returns `target`; on exhaustion attach the container logs.

    Everything here is a readiness probe: both containers report `running` well before amuled
    listens or uvicorn has bound its socket. Their logs are THE diagnostic, so a failure carries
    them.
    """
    last = "<never ran>"
    for _ in range(attempts):
        last = probe.read()
        if last == target:
            return
        time.sleep(delay)  # noqa: TID251
    logs = _run("logs", "--no-color", "--tail", "80", files=files, timeout=60)
    raise AssertionError(
        f"{label}: expected {target!r}, last was {last!r}\n--- logs ---\n{logs.stdout}{logs.stderr}"
    )


_WEBUI_HEALTH = (
    "import urllib.request;print(urllib.request.urlopen('http://localhost:8080/health').status)"
)
# From the aMule container: a webui bound to the core's loopback only fails it. /metrics, since
# /health fails once the eD2k channel's alert opens.
_WEBUI_METRICS_FROM_ED2K = (
    f"import urllib.request;print(urllib.request.urlopen('http://{_CORE}:8080/metrics').status)"
)

# The node metrics on the webui's port.
_METRICS_ON_8080 = (
    "import urllib.request;print(urllib.request.urlopen('http://localhost:8080/metrics').status)"
)
# No second HTTP server: the 4.x metrics port refuses the connection.
_NO_METRICS_SERVER_ON_9090 = (
    "import errno, socket;"
    "print(socket.socket().connect_ex(('localhost', 9090)) == errno.ECONNREFUSED)"
)

# amuleapi is supervised by amuled, not by s6, so s6-svstat says nothing about it. Read from the
# core, by the service name the core itself uses, its /health proves the wiring.
_AMULEAPI_HEALTH = (
    "import urllib.request;"
    f"print(urllib.request.urlopen('http://{_AMULE}:4711/api/v1/health').status)"
)

# The core's own status reading of amuled: "No reading yet." or an unreachable client prints no.
_DASHBOARD_READS_AMULED = (
    "import urllib.request;"
    "page = urllib.request.urlopen('http://localhost:8080/').read().decode();"
    "print('<dt>API reachable</dt><dd>yes</dd>' in page)"
)


@contextmanager
def _fresh_stack(files: tuple[Path, ...]) -> Iterator[tuple[Path, ...]]:
    """The stack of `files` on a fresh state directory, and the surrounding tear-down.

    The three subdirectories are created HERE, by the invoking user, rather than left to the
    daemon: compose would create a missing bind source as root, which is not the shape an
    operator's `deploy/` has.
    """
    if os.getuid() == 0:
        pytest.fail("run as a non-root user: PUID 0 would pass the data/ ownership check")
    _down(files)
    shutil.rmtree(_STATE_DIRECTORY, ignore_errors=True)
    for name in _STATE_SUBDIRECTORIES:
        (_STATE_DIRECTORY / name).mkdir(parents=True)
    try:
        yield files
    finally:
        _down(files)
        shutil.rmtree(_STATE_DIRECTORY, ignore_errors=True)


@pytest.fixture
def project_files() -> Iterator[tuple[Path, ...]]:
    """The smoke stack."""
    with _fresh_stack((_SMOKE,)) as files:
        yield files


def test_the_harness_hides_everything_but_the_daemon_selectors() -> None:
    env = _docker_env({"DOCKER_CONTEXT": "chosen", "HOME": "/somewhere"}, _SMOKE_ENV)

    assert env["DOCKER_CONTEXT"] == "chosen"
    assert env["PUID"] == str(os.getuid())
    assert "HOME" not in env  # the sanitised environment is what keeps the smoke reproducible


def test_a_chosen_daemon_that_answers_nothing_fails_the_call() -> None:
    """Negative path of the two daemon selectors, which is the only side worth proving.

    Without the allowlist the variable never reaches the CLI: the call quietly lands on the
    machine's default daemon and SUCCEEDS, which is how a run meant for one engine ends up
    exercising another. Pointing it at a socket nothing listens on must therefore fail.
    """
    caller_env = {**os.environ, "DOCKER_HOST": "unix:///nonexistent/p2pwatch-smoke.sock"}
    compose_run = _run("ps", files=(_SMOKE,), timeout=120, caller_env=caller_env)

    assert compose_run.returncode != 0, compose_run.stdout
    assert "p2pwatch-smoke.sock" in compose_run.stderr + compose_run.stdout


@pytest.mark.skipif(_USES_PREBUILT, reason="image prebuilt in CI - nothing to build")
def test_build_succeeds(project_files: tuple[Path, ...]) -> None:
    compose_run = _run("build", files=project_files, timeout=1800)
    assert compose_run.returncode == 0, compose_run.stderr


def _up_until_ed2k_is_healthy(
    files: tuple[Path, ...], *, env: Mapping[str, str] | None = None
) -> None:
    compose_run = _run("up", "-d", *_BUILD_FLAGS, files=files, timeout=1800, env=env)
    assert compose_run.returncode == 0, compose_run.stderr
    # `healthy` means amuleapi answers and reports its link to amuled.
    health = _PsFieldProbe(service=_AMULE, field="Health", files=files)
    _wait_for("health", probe=health, target="healthy", files=files)


def test_the_two_containers_work_together(project_files: tuple[Path, ...]) -> None:
    """Both run, the core reads amuled at `ed2k:4711`, and writes data/ as PUID."""
    _up_until_ed2k_is_healthy(project_files)
    for service in (_CORE, _AMULE):
        state = _PsFieldProbe(service=service, field="State", files=project_files)
        _wait_for(f"{service} state", probe=state, target="running", files=project_files)
    # The core serves the read-only webui in-process, on a bind fixed at 0.0.0.0:8080 in code.
    # Polled from the other container, so no host port is needed.
    _wait_for(
        "webui /metrics from ed2k",
        probe=_ExecProbe(
            service=_AMULE, command=("python3", "-c", _WEBUI_METRICS_FROM_ED2K), files=project_files
        ),
        target="200",
        files=project_files,
    )
    health = _PsFieldProbe(service=_CORE, field="Health", files=project_files)
    _wait_for(f"{_CORE} health", probe=health, target="healthy", files=project_files)
    _wait_for(
        "node metrics on 8080",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _METRICS_ON_8080), files=project_files
        ),
        target="200",
        files=project_files,
    )
    assert _exec(_CORE, "python", "-c", _NO_METRICS_SERVER_ON_9090, files=project_files) == "True"
    _wait_for(
        "amuleapi /health",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _AMULEAPI_HEALTH), files=project_files
        ),
        target="200",
        files=project_files,
    )
    _wait_for(
        "dashboard reading of amuled",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _DASHBOARD_READS_AMULED), files=project_files
        ),
        target="True",
        files=project_files,
        attempts=60,
    )
    # Read in the container: Docker Desktop's file sharing shows every file as the host user's.
    owner = _exec(_CORE, "stat", "-c", "%u", "/data/catalog.db", files=project_files)
    assert owner == str(os.getuid())
    assert _exec(_CORE, "printenv", "SQLITE_TMPDIR", files=project_files) == "/data"


_PORT_SYNC_SERVICE = "/etc/services.d/port-sync"
_AMULED_SERVICE = "/etc/services.d/amuled"


def test_port_sync_stays_down_with_port_sync_unset(project_files: tuple[Path, ...]) -> None:
    _up_until_ed2k_is_healthy(project_files)
    time.sleep(30)  # noqa: TID251

    # A run script respawned every second would read `true` wanted up and an updownfor under 2.
    fields = "up,wantedup,normallyup,updownfor"
    up, wantedup, normallyup, updownfor = _exec(
        _AMULE, "s6-svstat", "-o", fields, _PORT_SYNC_SERVICE, files=project_files
    ).split()
    assert (up, wantedup, normallyup) == ("false", "false", "false")
    assert int(updownfor) >= 25
    assert _exec(_AMULE, "s6-svstat", "-o", "up", _AMULED_SERVICE, files=project_files) == "true"


# gluetun's control server at port-sync's default URL: in the vpn variant `ed2k` shares gluetun's
# network namespace, so the stand-in serves its answer from `ed2k`'s own localhost:8000.
_GLUETUN_STAND_IN_ROOT = "/tmp/gluetun-stand-in"
_GLUETUN_STAND_IN_LOG = "/tmp/gluetun-stand-in.log"
_FORWARDED_PORT = 40123

_AMULE_CONF_LISTEN_PORTS = """
import configparser
parser = configparser.RawConfigParser(strict=False)
parser.read("/home/amule/.aMule/amule.conf")
print(parser.get("eMule", "Port", fallback=None), parser.get("eMule", "UDPPort", fallback=None))
"""


def _serve_forwarded_port(port: int, *, files: tuple[Path, ...]) -> None:
    """Have the stand-in answer `{"port": <port>}`, its file replaced whole."""
    answer = f"{_GLUETUN_STAND_IN_ROOT}/v1/portforward"
    script = (
        f"mkdir -p {_GLUETUN_STAND_IN_ROOT}/v1"
        f" && printf '{{\"port\": {port}}}' > {answer}.tmp && mv {answer}.tmp {answer}"
    )
    assert _exec(_AMULE, "sh", "-c", script, files=files) == ""


def _forwarded_port_requests(files: tuple[Path, ...]) -> int:
    """How many times the stand-in served `/v1/portforward`, from its access log."""
    count = _exec(_AMULE, "grep", "-c", "GET /v1/portforward", _GLUETUN_STAND_IN_LOG, files=files)
    return int(count) if count.isdigit() else 0


@dataclass(frozen=True, kw_only=True)
class _ForwardedPortRequestsProbe(ReadinessProbe):
    """A readiness probe reading whether the stand-in served `/v1/portforward` `at_least` times."""

    at_least: int
    files: tuple[Path, ...]

    def read(self) -> str:
        return str(_forwarded_port_requests(self.files) >= self.at_least)


def _listen_ports(files: tuple[Path, ...]) -> str:
    """amule.conf's `Port` and `UDPPort`, read in `ed2k`."""
    return _exec(_AMULE, "python3", "-c", _AMULE_CONF_LISTEN_PORTS, files=files)


def _amuled_up_and_pid(files: tuple[Path, ...]) -> str:
    """Whether amuled is up, and its pid."""
    return _exec(_AMULE, "s6-svstat", "-o", "up,pid", _AMULED_SERVICE, files=files)


# "True True" once a TCP socket listens on the port, and UDP sockets sit on it and on port + 3.
_LISTENS_ON = """
import sys
from pathlib import Path
port = int(sys.argv[1])
def ports(protocol, state):
    paths = [Path("/proc/net", protocol + suffix) for suffix in ("", "6")]
    tables = [path.read_text().splitlines()[1:] for path in paths if path.exists()]
    rows = [line.split() for lines in tables for line in lines]
    return {int(row[1].rsplit(":", 1)[1], 16) for row in rows if state in (None, row[3])}
print(port in ports("tcp", "0A"), {port, port + 3} <= ports("udp", None))
"""


def test_port_sync_sets_the_forwarded_port_live_only_when_it_moved(
    project_files: tuple[Path, ...],
) -> None:
    """The stand-in first serves the port amuled listens on, then another one."""
    _up_until_ed2k_is_healthy(project_files)
    ports_before = _listen_ports(project_files)
    port, _ = ports_before.split()
    up, pid_before = _amuled_up_and_pid(project_files).split()
    assert up == "true"
    _serve_forwarded_port(int(port), files=project_files)
    serve = f"exec python3 -u -m http.server 8000 -d {_GLUETUN_STAND_IN_ROOT}"
    stand_in = _run(
        "exec",
        "-T",
        "-d",
        _AMULE,
        "sh",
        "-c",
        f"{serve} 2> {_GLUETUN_STAND_IN_LOG}",
        files=project_files,
        timeout=60,
    )
    assert stand_in.returncode == 0, stand_in.stderr
    assert _exec(_AMULE, "s6-svc", "-u", _PORT_SYNC_SERVICE, files=project_files) == ""

    # One round runs at a time: a second request means the first round has finished.
    _wait_for(
        "two rounds of port-sync",
        probe=_ForwardedPortRequestsProbe(at_least=2, files=project_files),
        target="True",
        files=project_files,
    )
    assert _listen_ports(project_files) == ports_before
    assert _amuled_up_and_pid(project_files) == f"true {pid_before}"

    _serve_forwarded_port(_FORWARDED_PORT, files=project_files)
    _wait_for(
        "amuled's listeners on the forwarded port",
        probe=_ExecProbe(
            service=_AMULE,
            command=("python3", "-c", _LISTENS_ON, str(_FORWARDED_PORT)),
            files=project_files,
        ),
        target="True True",
        files=project_files,
    )
    # amuled saves the ports itself; port-sync's next round reads them back through amuleapi.
    assert _listen_ports(project_files) == f"{_FORWARDED_PORT} {_FORWARDED_PORT}"
    assert _amuled_up_and_pid(project_files) == f"true {pid_before}"
    assert _exec(_CORE, "python", "-c", _AMULEAPI_HEALTH, files=project_files) == "200"


# The pids, one per line, of `ed2k`'s processes whose argv starts with the script's arguments.
_PIDS_BY_ARGV_PREFIX = """
import sys
from pathlib import Path
prefix = [argument.encode() for argument in sys.argv[1:]]
for process in Path("/proc").iterdir():
    try:
        argv = (process / "cmdline").read_bytes().split(b"\\0") if process.name.isdigit() else []
    except OSError:
        continue
    if argv[: len(prefix)] == prefix:
        print(process.name)
"""

_AMULED_ARGV = ("amuled",)
_PORT_SYNC_ARGV = ("python", "-m", "p2pwatch_amule", "port-sync")
_AMULEAPI_ARGV = ("/usr/local/bin/amuleapi",)


def _pids(argv_prefix: tuple[str, ...], *, files: tuple[Path, ...]) -> str:
    """The pids of `ed2k`'s processes whose argv starts with `argv_prefix`, read from /proc."""
    return _exec(_AMULE, "python3", "-c", _PIDS_BY_ARGV_PREFIX, *argv_prefix, files=files)


@dataclass(frozen=True, kw_only=True)
class _OneProcessProbe(ReadinessProbe):
    """A readiness probe reading whether one process of `ed2k` has an argv starting with
    `argv_prefix`."""

    argv_prefix: tuple[str, ...]
    files: tuple[Path, ...]

    def read(self) -> str:
        return str(_pids(self.argv_prefix, files=self.files).isdigit())


def _signal_the_one_process(
    signal: str, *, argv_prefix: tuple[str, ...], files: tuple[Path, ...]
) -> None:
    """Send `signal` to the one process of `ed2k` whose argv starts with `argv_prefix`."""
    one_process = _OneProcessProbe(argv_prefix=argv_prefix, files=files)
    _wait_for(f"one process {argv_prefix}", probe=one_process, target="True", files=files)
    pid = _pids(argv_prefix, files=files)
    # The image has no kill binary: the shell's builtin.
    assert _exec(_AMULE, "sh", "-c", f"kill -{signal} {pid}", files=files) == ""


def _ed2k_logs(files: tuple[Path, ...]) -> str:
    return _run("logs", "--no-color", _AMULE, files=files, timeout=60).stdout


@pytest.mark.parametrize(
    ("service", "argv_prefix"),
    [("amuled", _AMULED_ARGV), ("port-sync", _PORT_SYNC_ARGV)],
    ids=["amuled", "port-sync"],
)
def test_a_service_that_dies_unasked_stops_the_container(
    *, service: str, argv_prefix: tuple[str, ...], project_files: tuple[Path, ...]
) -> None:
    """Docker's restart policy then restarts it, which the smoke stack leaves out."""
    _up_until_ed2k_is_healthy(project_files)
    assert _exec(_AMULE, "s6-svc", "-u", f"/etc/services.d/{service}", files=project_files) == ""

    _signal_the_one_process("KILL", argv_prefix=argv_prefix, files=project_files)

    state = _PsFieldProbe(service=_AMULE, field="State", files=project_files)
    _wait_for(f"{_AMULE} state", probe=state, target="exited", files=project_files)
    assert f"finish {service}: exit 256 signal 9 wantedup true" in _ed2k_logs(project_files)


def test_a_service_stopped_through_s6_leaves_the_container_up(
    project_files: tuple[Path, ...],
) -> None:
    _up_until_ed2k_is_healthy(project_files)

    assert _exec(_AMULE, "s6-svc", "-d", _AMULED_SERVICE, files=project_files) == ""
    time.sleep(10)  # noqa: TID251

    assert _ps_field(_AMULE, field="State", files=project_files) == "running"
    assert _exec(_AMULE, "s6-svstat", "-o", "up", _AMULED_SERVICE, files=project_files) == "false"
    assert "finish amuled: exit 0 signal 0 wantedup false" in _ed2k_logs(project_files)


def test_a_compose_stop_lets_amuled_save_and_exit(project_files: tuple[Path, ...]) -> None:
    _up_until_ed2k_is_healthy(project_files)

    compose_run = _run("stop", _AMULE, files=project_files, timeout=60)

    assert compose_run.returncode == 0, compose_run.stderr
    assert _ps_field(_AMULE, field="State", files=project_files) == "exited"
    # Exit 0, not signal 15: amuled met one SIGTERM, a second one kills it unsaved.
    assert "finish amuled: exit 0 signal 0 wantedup false" in _ed2k_logs(project_files)
    amuled_log = (_STATE_DIRECTORY / "amule" / "logfile").read_text(errors="replace")
    assert "aMule shutdown completed." in amuled_log


def test_ed2k_is_unhealthy_without_amuleapi_until_restarted(
    project_files: tuple[Path, ...],
) -> None:
    """amuleapi exits 0 on SIGTERM, which amuled never relaunches."""
    _up_until_ed2k_is_healthy(project_files)

    _signal_the_one_process("TERM", argv_prefix=_AMULEAPI_ARGV, files=project_files)

    health = _PsFieldProbe(service=_AMULE, field="Health", files=project_files)
    _wait_for(f"{_AMULE} health", probe=health, target="unhealthy", files=project_files)
    compose_run = _run("restart", _AMULE, files=project_files, timeout=120)
    assert compose_run.returncode == 0, compose_run.stderr
    _wait_for(f"{_AMULE} health", probe=health, target="healthy", files=project_files)


# --- The core's stop ---------------------------------------------------------------------------
#
# Timed from the test, compose's own calls included. The smoke stack sets no restart policy, so a
# core that exits stays `exited`.

# deploy/compose.yml's stop_grace_period, past which Docker kills the core.
_STOP_GRACE_SECONDS = 30

# The dashboard's restart button: its POST, whose redirect is not followed.
_RESTART_FROM_THE_WEBUI = (
    "import http.client;"
    "connection = http.client.HTTPConnection('localhost', 8080);"
    "connection.request('POST', '/controls/restart');"
    "print(connection.getresponse().status)"
)


def _shutdown_deadline_seconds() -> float:
    """tests/smoke/crawler.yml's `shutdown_deadline_seconds`."""
    config = yaml.safe_load((_REPOSITORY_ROOT / "tests/smoke/crawler.yml").read_text())
    return float(config["shutdown_deadline_seconds"])


def _up_until_the_core_reads_amuled(files: tuple[Path, ...]) -> None:
    """Up until the supervisor runs, which arms the deadline once it sees the shutdown."""
    _up_until_ed2k_is_healthy(files)
    _wait_for(
        "dashboard reading of amuled",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _DASHBOARD_READS_AMULED), files=files
        ),
        target="True",
        files=files,
        attempts=60,
    )


def _compose_stop_of_the_core(files: tuple[Path, ...]) -> None:
    compose_run = _run(
        "stop", "--timeout", str(_STOP_GRACE_SECONDS), _CORE, files=files, timeout=120
    )
    assert compose_run.returncode == 0, compose_run.stderr


def _restart_from_the_webui(files: tuple[Path, ...]) -> None:
    """The shutdown requested inside the process, then the core's exit awaited."""
    assert _exec(_CORE, "python", "-c", _RESTART_FROM_THE_WEBUI, files=files) == "303"
    # Its own exit code is the core's, which the test reads apart.
    _run("wait", _CORE, files=files, timeout=120)


@dataclass(kw_only=True)
class _StoppedCore:
    """Read at the end of `_timed`'s block: unset inside it, so a read there raises."""

    seconds: float = field(init=False)
    state_and_exit_code: tuple[str, str] = field(init=False)
    log: str = field(init=False)


@contextmanager
def _timed(files: tuple[Path, ...]) -> Iterator[_StoppedCore]:
    """Its body, which stops the core and returns once it has exited, timed; then the core's
    state, its exit code and its log."""
    stop = _StoppedCore()
    start = time.monotonic()  # noqa: TID251
    yield stop
    stop.seconds = time.monotonic() - start  # noqa: TID251
    # A running container's exit code is 0 too.
    stop.state_and_exit_code = (
        _ps_field(_CORE, field="State", files=files),
        _ps_field(_CORE, field="ExitCode", files=files),
    )
    stop.log = _run("logs", "--no-color", _CORE, files=files, timeout=60).stdout


def test_a_compose_stop_of_the_core_exits_0_before_its_deadline(
    project_files: tuple[Path, ...],
) -> None:
    _up_until_the_core_reads_amuled(project_files)

    with _timed(project_files) as stop:
        _compose_stop_of_the_core(project_files)

    assert stop.state_and_exit_code == ("exited", "0"), stop.log[-4000:]
    assert "Databases closed: exiting." in stop.log, stop.log[-4000:]
    assert stop.seconds < _shutdown_deadline_seconds()


def test_a_compose_stop_with_ed2k_frozen_exits_0_once_the_deadline_cuts_the_logout(
    project_files: tuple[Path, ...],
) -> None:
    _up_until_the_core_reads_amuled(project_files)
    assert _run("pause", _AMULE, files=project_files, timeout=60).returncode == 0

    try:
        with _timed(project_files) as stop:
            _compose_stop_of_the_core(project_files)
    finally:
        _run("unpause", _AMULE, files=project_files, timeout=60)

    assert stop.state_and_exit_code == ("exited", "0"), stop.log[-4000:]
    assert "Shutdown deadline elapsed" in stop.log, stop.log[-4000:]
    assert stop.seconds < _shutdown_deadline_seconds() + LAST_RESORT_MARGIN_SECONDS


def test_the_webui_s_restart_exits_the_core_0_before_its_deadline(
    project_files: tuple[Path, ...],
) -> None:
    _up_until_the_core_reads_amuled(project_files)

    with _timed(project_files) as stop:
        _restart_from_the_webui(project_files)

    assert stop.state_and_exit_code == ("exited", "0"), stop.log[-4000:]
    assert "Databases closed: exiting." in stop.log, stop.log[-4000:]
    assert stop.seconds < _shutdown_deadline_seconds()


def _render(variant: str, *, tmp_path: Path) -> Any:
    """`docker compose config` of a copy of deploy/'s compose files, switched to `variant`.

    Copied, so the `.env` it needs never lands in deploy/, where a developer's secrets live. No
    PUID in the process environment: the included file can only take it from the parent's `.env`.
    """
    for source in _DEPLOY.glob("**/*compose.yml"):
        copy = tmp_path / source.relative_to(_DEPLOY)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(source.read_text())
    compose = tmp_path / "compose.yml"
    text = compose.read_text()
    assert text.count(_DIRECT_INCLUDE) == 1, "compose.yml must name the direct include once"
    compose.write_text(text.replace(_DIRECT_INCLUDE, f"ed2k/{variant}.compose.yml"))
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in _RENDER_DOTENV.items()))

    compose_run = subprocess.run(
        ["docker", "compose", "-f", str(compose), "config", "--format", "json"],
        cwd=tmp_path,
        env=_docker_env(os.environ),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert compose_run.returncode == 0, compose_run.stderr
    rendered = json.loads(compose_run.stdout)
    assert not rendered.get("volumes"), f"named volumes are gone, got {rendered['volumes']}"
    return rendered


def _binds(service: Any) -> dict[str, tuple[Path, bool]]:
    """Each bind mount of a rendered service: target -> (source, read-only)."""
    return {v["target"]: (Path(v["source"]), bool(v.get("read_only"))) for v in service["volumes"]}


def _ports(service: Any) -> set[tuple[int, str]]:
    """Each port a rendered service publishes: (container port, protocol)."""
    return {(p["target"], p["protocol"]) for p in service.get("ports", [])}


@pytest.mark.parametrize("variant", _VARIANTS)
def test_the_deploy_layout_renders(*, variant: str, tmp_path: Path) -> None:
    """The core and `ed2k` render from deploy/compose.yml, `ed2k` from its own directory."""
    services = _render(variant, tmp_path=tmp_path)["services"]
    ed2k_directory = tmp_path / "ed2k"
    core, ed2k = services[_CORE], services[_AMULE]

    assert ed2k["environment"]["PUID"] == _RENDER_DOTENV["PUID"]
    # Interpolated by the included file alone: the core takes AMULE_API_PASSWORD.
    assert ed2k["environment"]["AMULE_EC_PASSWORD"] == _RENDER_DOTENV["AMULE_EC_PASSWORD"]
    assert core["user"] == f"{_RENDER_DOTENV['PUID']}:{_RENDER_DOTENV['PGID']}"
    for source, _ in _binds(ed2k).values():
        assert source.is_relative_to(ed2k_directory), f"{source} is outside {ed2k_directory}"
    assert _binds(core)["/downloads"] == (ed2k_directory / "downloads", True)
    assert _binds(core)["/data"] == (tmp_path / "data", False)
    assert "network_mode" not in core  # the core stays outside the tunnel
    assert _ports(core) == {(8080, "tcp")}
    # A dead service restarts the container through this policy alone: the smoke sets none.
    assert ed2k["restart"] == "unless-stopped"
    assert ed2k["healthcheck"]["test"] == ["CMD", "python", "-m", "p2pwatch_amule", "health"]
    # 30 min: above the 10 min of a first start upgrading a v4 catalog, before the webui serves.
    assert core.get("healthcheck") == {
        "test": ["CMD", "python", "-m", "p2pwatch", "health"],
        "interval": "30s",
        "timeout": "3s",
        "retries": 3,
        "start_period": "30m0s",
        "start_interval": "30s",
    }

    if variant == "direct":
        assert set(services) == {_CORE, _AMULE}
        assert _ports(ed2k) == {(4711, "tcp"), (4662, "tcp"), (4672, "udp")}
        return
    assert set(services) == {_CORE, _AMULE, "ed2k-gluetun"}
    aliases = services["ed2k-gluetun"]["networks"]["default"]["aliases"]
    assert _AMULE in aliases
    assert ed2k["network_mode"] == "service:ed2k-gluetun"
    assert ed2k["environment"]["PORT_SYNC"] == _RENDER_DOTENV["VPN_PORT_FORWARDING"]
    gluetun = services["ed2k-gluetun"]
    assert _ports(gluetun) == {(4711, "tcp")}
    assert "ports" not in ed2k
    assert gluetun["restart"] == "unless-stopped"


def test_gluetun_opens_only_the_forwarded_port_read(tmp_path: Path) -> None:
    """Every container of the compose network reaches gluetun's control server: one role opens."""
    rendered = _render("vpn", tmp_path=tmp_path)
    gluetun = rendered["services"]["ed2k-gluetun"]

    # Kept, the default role takes every route no file role names, `PUT /v1/vpn/status` included.
    assert "HTTP_CONTROL_SERVER_AUTH_DEFAULT_ROLE" not in gluetun["environment"]
    [mount] = gluetun["configs"]
    assert mount["target"] == "/gluetun/auth/config.toml"
    roles = tomllib.loads(rendered["configs"][mount["source"]]["content"])
    assert roles == {
        "roles": [{"name": "port-sync", "auth": "none", "routes": ["GET /v1/portforward"]}]
    }


# --- Completion scenario (scope-reduction spec §4) ---------------------------------------------
#
# amuled's IncomingDir, written by the startup one-shot into amule.conf. A file dropped there is
# hashed and shared at the next amuled start, which is how we obtain a REAL ed2k hash without
# ever computing one ourselves.
_INCOMING_DIRECTORY = "/downloads/incoming"
_SEEDED_TARGET = "062A"
_SEEDED_SIZE = 65536

# Read from the core, at the address fixed in code (`_AMULE_API_ADDRESS`).
_API_HOST, _API_PORT = _AMULE, 4711

_SHARED_HASHES = f"""
import asyncio, json
from datetime import timedelta
import httpx
from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.application.ports.driven.search_start_reader import SearchStartReader
from p2pwatch.application.ports.driven.search_start_writer import SearchStartWriter

# This script searches nothing: no start to space, none to keep.
class NoSearchStarts(SearchStartReader, SearchStartWriter):
    def read_latest_starts(self, client_name):
        return ()

    def set_latest_start(self, client_name, *, start):
        pass

async def main() -> None:
    search_starts = NoSearchStarts()
    client = AmuleApiClient(
        {_API_HOST!r},
        client_name="amuled",
        port={_API_PORT},
        password={_API_PASSWORD!r},
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=500,
        progress_poll_interval=timedelta(seconds=5),
        monotonic_clock=AsyncioMonotonicClock(),
        wall_clock=SystemWallClock(),
        search_start_writer=search_starts,
        search_start_reader=search_starts,
        transport_factory=httpx.AsyncHTTPTransport,
    )
    async with client:
        completed = [d.file.native_id for d in await client.downloads() if d.completed]
    print(json.dumps(sorted(completed)))

asyncio.run(main())
"""

_SEED_ROW = f"""
import datetime, sqlite3, sys
from p2pwatch.adapters.driven.persistence_sqlite.micros import instant_to_micros
from p2pwatch.domain.file_key import FileKey, Network
now_micros = instant_to_micros(datetime.datetime.now(datetime.UTC))
file = FileKey(network=Network.ED2K, native_id=sys.argv[1])
connection = sqlite3.connect("/data/local.db", timeout=30)
connection.execute(
    "INSERT INTO downloads (file_id, network, native_id, target_id, state, queued_at_micros,"
    " latest_seen_at_micros)"
    " VALUES (?, ?, ?, {_SEEDED_TARGET!r}, 'downloading', ?, ?)",
    (file.file_id, file.network, file.native_id, now_micros, now_micros),
)
connection.commit()
"""

_READ_ROW = """
import sqlite3, sys
connection = sqlite3.connect("/data/local.db", timeout=30)
connection.row_factory = sqlite3.Row
row = connection.execute(
    "SELECT state, completed_at_micros IS NOT NULL AS completed FROM downloads WHERE native_id = ?",
    (sys.argv[1],),
).fetchone()
print(row["state"], bool(row["completed"]))
"""


def _exec_python(script: str, *args: str, files: tuple[Path, ...]) -> str:
    """Run `script` with the container's python and return its stdout (fails loudly)."""
    compose_run = _run("exec", "-T", _CORE, "python", "-c", script, *args, files=files, timeout=120)
    assert compose_run.returncode == 0, f"{compose_run.stdout}{compose_run.stderr}"
    return compose_run.stdout.strip()


def _shared_hashes_output(files: tuple[Path, ...]) -> str:
    return _exec(_CORE, "python", "-c", _SHARED_HASHES, files=files)


def _parsed_hashes(output: str) -> frozenset[str] | None:
    """Hashes amuled shares, or `None` when the amuleapi call itself did not complete.

    `None` is a READINESS state, not a result: while `ed2k` restarts, the API answers
    `503 ec_unavailable` or nothing at all. Callers poll on it.
    """
    try:
        return frozenset(json.loads(output))
    except json.JSONDecodeError:
        return None


def _shared_hashes(files: tuple[Path, ...]) -> frozenset[str] | None:
    """Hashes amuled currently shares, read over the API from the core."""
    return _parsed_hashes(_shared_hashes_output(files))


# An `ed2k` restart: s6 stopping amuled, the boot step, amuled's start, its hashing of IncomingDir.
_RESTART_DEADLINE_SECONDS = 180.0


def _wait_new_shared_hash(
    before: frozenset[str],
    *,
    files: tuple[Path, ...],
    deadline_seconds: float = _RESTART_DEADLINE_SECONDS,
    delay: float = 2.0,
) -> str:
    """Poll until exactly one hash appeared in amuled's shared list, and return it.

    Called right after `ed2k`'s restart, so it is the readiness probe for the restart TOO: amuled
    is still starting for the first polls (amuleapi refuses or resets), then hashes the
    IncomingDir asynchronously. A failed amuleapi call is therefore a poll iteration,
    not a failure. Bounded by time, not by polls: one poll lasts up to the exec's timeout.
    The "exactly one" bound is what identifies OUR file: the smoke amuled shares nothing else at
    that point (its only queue entry has no sources and no bytes, so it is not shared yet).
    """
    deadline = time.monotonic() + deadline_seconds  # noqa: TID251
    last = "<never ran>"
    while True:
        last = _shared_hashes_output(files)
        current = _parsed_hashes(last)
        if current is not None and len(current - before) == 1:
            return next(iter(current - before))
        if time.monotonic() >= deadline:  # noqa: TID251
            break
        time.sleep(delay)  # noqa: TID251
    state = _ps_field(_AMULE, field="State", files=files)
    health = _ps_field(_AMULE, field="Health", files=files)
    logs = _run("logs", "--no-color", "--tail", "80", _AMULE, files=files, timeout=60)
    raise AssertionError(
        f"expected exactly one new shared hash within {deadline_seconds:.0f}s, last reading"
        f" {last!r} (before: {sorted(before)}), {_AMULE} {state}/{health}\n"
        f"--- {_AMULE} logs ---\n{logs.stdout}{logs.stderr}"
    )


def test_a_file_amuled_shares_is_recorded_completed(project_files: tuple[Path, ...]) -> None:
    """End to end: amuled shares a file that left the queue, the crawler completes and notifies.

    Drives the running containers rather than an in-process cycle, so the whole path (real HTTP
    call from the core to `ed2k`, real amuled behind amuleapi, real local.db on a bind mount) is
    exercised without building a parallel harness. The ed2k hash is never computed here; amuled
    computes it and we read it back over the API, which is what makes seeding a matching row
    possible at all.
    """
    _up_until_ed2k_is_healthy(project_files)
    _wait_for(
        "webui /health",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _WEBUI_HEALTH), files=project_files
        ),
        target="200",
        files=project_files,
    )

    before = _shared_hashes(project_files)
    assert before is not None, "amuleapi must answer before the restart"
    drop = _run(
        "exec",
        "-T",
        _AMULE,
        "sh",
        "-c",
        f"head -c {_SEEDED_SIZE} /dev/urandom > {_INCOMING_DIRECTORY}/p2pwatch-smoke.bin",
        files=project_files,
        timeout=120,
    )
    assert drop.returncode == 0, f"{drop.stdout}{drop.stderr}"
    # amuled only scans its IncomingDir at startup, so the rescan is a restart of `ed2k`.
    restart = _run("restart", _AMULE, files=project_files, timeout=120)
    assert restart.returncode == 0, f"{restart.stdout}{restart.stderr}"
    native_id = _wait_new_shared_hash(before, files=project_files)

    # The file is shared and was never in the download queue: the completion signal is complete.
    _exec_python(_SEED_ROW, native_id, files=project_files)
    _wait_for(
        f"download {native_id}",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _READ_ROW, native_id), files=project_files
        ),
        target="completed True",
        files=project_files,
    )

    # The completion also reached the observability pipeline (the notification, target-labelled).
    logs = _run("logs", "--no-color", _CORE, files=project_files, timeout=60)
    assert f"download completed: {_SEEDED_TARGET}" in logs.stdout, logs.stdout[-4000:]


# --- The fault stack ---------------------------------------------------------------------------
#
# The smoke stack under tests/faults/compose.yaml: a gotify server the core notifies through two
# operations destinations, the second's token wrong, short health settings, the downloads on a small
# tmpfs. Each test reads the alerts gotify received, leaving aside the channel alerts the stack
# holds open without an eD2k server. gotify's API: https://gotify.net/api-docs (v3.1.1's spec).
_FAULTS = _REPOSITORY_ROOT / "tests/faults/compose.yaml"
_GOTIFY = "gotify"
# The overlay's GOTIFY_DEFAULTUSER_PASS, under gotify's default admin name.
_GOTIFY_ADMIN = "admin:fault-gotify-password"

_AMULED_UNREACHABLE = "amuled unreachable for 4 s"
_AMULED_REACHABLE = "amuled reachable again"
_REFUSED_DESTINATION = "gotify operations 2 does not take our notifications"
_DISK_LOW = "amuled download disk low: under the 0.1 GiB floor"
_DISK_ABOVE_FLOOR = "amuled download disk above its floor again"

# Past the 64 MiB floor in the 128 MiB tmpfs.
_FILL_BYTES = 96 * 2**20
_FILL_PATH = "/downloads/fill.bin"


@pytest.fixture
def fault_files() -> Iterator[tuple[Path, ...]]:
    """The fault stack."""
    with _fresh_stack((_SMOKE, _FAULTS)) as files:
        yield files


def _gotify_application_token(files: tuple[Path, ...]) -> str:
    """A new application's token: `POST /application` as gotify's admin, its answer's `token`."""
    compose_run = _run(
        "exec",
        "-T",
        _GOTIFY,
        "curl",
        "-fsS",
        "-u",
        _GOTIFY_ADMIN,
        "-H",
        "Content-Type: application/json",
        "-d",
        '{"name": "p2pwatch"}',
        "http://localhost/application",
        files=files,
        timeout=60,
    )
    assert compose_run.returncode == 0, compose_run.stderr
    return str(json.loads(compose_run.stdout)["token"])


def _up_with_gotify(files: tuple[Path, ...]) -> None:
    """gotify first, then amuled and the core, which notifies the application the test created."""
    compose_run = _run("up", "-d", _GOTIFY, files=files, timeout=600)
    assert compose_run.returncode == 0, compose_run.stderr
    _wait_for(
        f"{_GOTIFY} health",
        probe=_PsFieldProbe(service=_GOTIFY, field="Health", files=files),
        target="healthy",
        files=files,
    )
    _up_until_ed2k_is_healthy(files, env={"GOTIFY_TOKEN": _gotify_application_token(files)})


def _json_in_gotify(*curl_arguments: str, files: tuple[Path, ...]) -> Any:
    """A JSON answer read with curl in gotify's container; the exec's failure as a string."""
    answer = _exec(_GOTIFY, "curl", "-sS", *curl_arguments, files=files)
    try:
        return json.loads(answer)
    except json.JSONDecodeError:
        return answer


def _messages(files: tuple[Path, ...]) -> dict[int, str] | str:
    """The first line of each message gotify received, by its id; the exec's failure as a string."""
    answer = _json_in_gotify("-u", _GOTIFY_ADMIN, "http://localhost/message?limit=200", files=files)
    if isinstance(answer, str):
        return answer
    return {message["id"]: message["message"].partition("\n")[0] for message in answer["messages"]}


def _latest_message(files: tuple[Path, ...]) -> int:
    """The id of the latest message gotify received, 0 before the first."""
    messages = _messages(files)
    assert not isinstance(messages, str), messages
    return max(messages, default=0)


def _received(first_line: str, *, after: int, files: tuple[Path, ...]) -> str:
    """`first_line` once a message gotify received after the message `after` starts with it, else
    the first line of each of those."""
    messages = _messages(files)
    if isinstance(messages, str):
        return messages
    first_lines = [line for message_id, line in sorted(messages.items()) if message_id > after]
    return first_line if first_line in first_lines else repr(first_lines)


@dataclass(frozen=True, kw_only=True)
class _ReceivedProbe(ReadinessProbe):
    """A readiness probe waiting for a message gotify received after the message `after`."""

    first_line: str
    after: int
    files: tuple[Path, ...]

    def read(self) -> str:
        return _received(self.first_line, after=self.after, files=self.files)


def _health_lists(check: str, *, files: tuple[Path, ...]) -> str:
    """Whether the core's /health names `check` among its failing ones."""
    answer = _json_in_gotify(f"http://{_CORE}:8080/health", files=files)
    if isinstance(answer, str):
        return answer
    return str(check in [failing["name"] for failing in answer["checks"]])


@dataclass(frozen=True, kw_only=True)
class _HealthListsProbe(ReadinessProbe):
    """A readiness probe reading whether the core's /health names `check` among its failing ones."""

    check: str
    files: tuple[Path, ...]

    def read(self) -> str:
        return _health_lists(self.check, files=self.files)


def _wait_received(first_line: str, *, after: int = 0, files: tuple[Path, ...]) -> None:
    _wait_for(
        "gotify's messages",
        probe=_ReceivedProbe(first_line=first_line, after=after, files=files),
        target=first_line,
        files=files,
        attempts=60,
    )


def test_amuled_stopped_then_started_is_alerted_then_ended(
    fault_files: tuple[Path, ...],
) -> None:
    _up_with_gotify(fault_files)
    _wait_for(
        "dashboard reading of amuled",
        probe=_ExecProbe(
            service=_CORE, command=("python", "-c", _DASHBOARD_READS_AMULED), files=fault_files
        ),
        target="True",
        files=fault_files,
        attempts=60,
    )
    # amuled may be alerted unreachable before it first answers: the alert ended, if it opened.
    listed = _HealthListsProbe(check=_AMULED_UNREACHABLE, files=fault_files)
    _wait_for("/health's checks", probe=listed, target="False", files=fault_files)

    stopped_after = _latest_message(fault_files)
    assert _exec(_AMULE, "s6-svc", "-d", _AMULED_SERVICE, files=fault_files) == ""
    _wait_received(_AMULED_UNREACHABLE, after=stopped_after, files=fault_files)
    _wait_for("/health's checks", probe=listed, target="True", files=fault_files)

    started_after = _latest_message(fault_files)
    assert _exec(_AMULE, "s6-svc", "-u", _AMULED_SERVICE, files=fault_files) == ""
    _wait_received(_AMULED_REACHABLE, after=started_after, files=fault_files)
    _wait_for("/health's checks", probe=listed, target="False", files=fault_files)


def test_a_destination_refusing_our_sends_is_alerted_on_the_other(
    fault_files: tuple[Path, ...],
) -> None:
    _up_with_gotify(fault_files)

    _wait_received(_REFUSED_DESTINATION, files=fault_files)


def test_the_disk_filled_past_its_floor_then_freed_is_alerted_then_ended(
    fault_files: tuple[Path, ...],
) -> None:
    _up_with_gotify(fault_files)

    fill = _run(
        "exec",
        "-T",
        _AMULE,
        "sh",
        "-c",
        f"head -c {_FILL_BYTES} /dev/zero > {_FILL_PATH}",
        files=fault_files,
        timeout=120,
    )
    assert fill.returncode == 0, f"{fill.stdout}{fill.stderr}"
    _wait_received(_DISK_LOW, files=fault_files)

    assert _exec(_AMULE, "rm", _FILL_PATH, files=fault_files) == ""
    _wait_received(_DISK_ABOVE_FLOOR, files=fault_files)
