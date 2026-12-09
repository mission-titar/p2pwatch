# Each `main` parses its command line, then builds and runs the chosen subcommand

Tier Spec, a lot inserted before lot 5 of `agents/specs/2026-11-04-v5-release-readiness.md`, settled with the operator
in its Discuss on 2026-12-09; the operator chose every decision below. The facts are measured at `766f9983`
(appendix C).

## 1. In short

From a package's `__main__.py`, a reader cannot follow the program: `main` builds a command line holding every
subcommand's objects and calls its `run`, which parses, dispatches and translates the outcome; and the crawl, like
three other subcommands, is reached through a driving port the composition implements (alone for the crawl and
port-sync, beside the use case for the boot and the coverage check), so the IDE stops on an abstract method. This lot
turns the flow the right way round in the six packages: `main` asks the command line to parse and builds the chosen
subcommand's objects alone; it runs a lifecycle itself, inside a block in which the command line turns its errors into
lines and an exit code, and hands a use case to the command line, which calls it.

## 2. What the operator will see

Nothing: every subcommand of the six packages keeps its arguments, defaults, help, lines and exit codes.

## 3. Decisions

- **D1. Each package's `main` parses its command line, then builds the chosen subcommand's objects alone, in one
  branch per subcommand.** *The program assembles itself at its entry point and
  then hands control over (Martin's Main component, Seemann's composition root), so a reader of `main` finds every
  subcommand's objects there, by their class.* Blocks 10 to 40 (Corrected: 10 to 45, block 40 split by package).
- **D2. The composition implements no driving port: the crawl and port-sync, which are lifecycles, are run by their
  composition's `run`; the boot and the coverage check, which are use cases, are built by `main`.** *A driving port
  is what a use case offers a driving adapter (D7 of the hexagonal spec); the exception the crawl's port made to it,
  and the three like it, go.* Blocks 10 to 30.
- **D3. The command line turns each subcommand's outcome into its lines and its exit code: `main` runs a lifecycle
  inside a `with` block the command line gives, and hands it a use case to call.** *Translating an outcome for the
  terminal is the driving adapter's role, its tests raising each error in the block; and `main` keeping the
  lifecycle's run, the IDE follows it into code, where a run handed to the command line stopped on a callback
  Protocol.* Blocks 10 to 40 (Corrected: 10 to 45, block 40 split by package).
- **D4. The command line turns the boot's variables into its settings, which the boot's use case receives at its
  call.** *A driving adapter translates the outside input into the port's request, as it does argv (Cockburn), and a
  use case receives that request at its call, as `ValidateConfig` receives its paths and `BumpAmule` its Dockerfile.*
  Block 20.
- **D5. `code-pattern-check` refuses a driving port imported under `composition/` or in a `__main__.py`.** *A rule of
  the gate keeps D2, where a convention relies on a reviewer; and the composition names what it builds by its class
  (D1), so it never needs a driving port's name.* Block 50.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks and tests that hold them: appendix B.

### Reading an entry point

- **A reader opens a package's `__main__.py` and follows its calls.** One call leads to `main`, which reads top to
  bottom: the parse, then one branch per subcommand building that subcommand's objects by their class, then running a
  lifecycle in the command line's block or handing a use case to the command line. *Today: `__main__` calls `run` on a
  command line built with every subcommand's objects, and `run` parses and dispatches.*
- **A reader follows `crawl` from `main` with the IDE's go to definition.** Each step lands on code: the command
  line's block that reports the crawl's errors, the crawl's composition, its composers, its lifecycle and its
  supervisor. *Today: it stops at `CrawlerRunner.run_crawler`, an abstract method.*
- **A reader follows `port-sync` from `main` the same way.** It lands on the command line's block, the port-sync's
  composition, then its lifecycle. *Today: it stops at `PortSyncLoopRunner.run_port_sync_loop`, an abstract method.*
- **A reader looks at what `main` does before choosing the subcommand.** It builds the command line and parses,
  nothing else, so a subcommand runs on its own objects alone. *Today: every subcommand's are built first, the merge's
  database connector included when the node crawls.*

### The composition

- **A composition module or a `__main__.py` imports a driving port.** `code-pattern-check` fails on it. *Today: five
  imports, four of them the bases of `CrawlerComposition`, `BootComposition`, `PortSyncComposition` and
  `UnitCoverageComposition`, and no check.*

### The exit codes

- **A test of a refusal's exit code.** It raises the error inside the command line's block, or gives the command
  line a use case that raises, and reads its line and its code; no fake stands for a composition. *Today: the tests
  go through fakes of the four ports the compositions implement.*

### What must not change

- Every subcommand of the six packages: its arguments, defaults, help, lines on stdout and stderr, and exit codes.
- The crawl's run: its resources' order, its stop's lines, its deadline and its last resort.
- A refused boot variable: one line on stderr, exit 1, nothing changed in the container.
- The coverage check's report directory: made in the temporary directory, removed after the check, even a failed one.
- The logging of the crawler's and the aMule container's command lines: configured once, a root logger that has a
  handler left as it is.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/crawler-main` | the crawler's `main`, its command line per subcommand, `CrawlerRunner` gone; the spec in its first commit | 560 lines, 16 files |
| 20 | `refactor/amule-main` | the aMule container's `main`, the boot's settings read by the command line, the two compositions' ports gone | 470 lines, 18 files |
| 30 | `refactor/coverage-checks-main` | `coverage_checks`'s `main`, the check's temporary directory opened there | 250 lines, 14 files |
| 40 | `refactor/dev-tools-main` | the same shape in `amule_bump`, `template_checks` and `vex_checks`; the architecture page's rule (Corrected: `amule_bump` and `template_checks` alone, block 40 split by package as this section allows, 750 lines and 20 files measured whole) | 465 lines, 17 files (Corrected: 304 lines, 11 files measured) |
| 45 | `refactor/vex-checks-main` | (Corrected: block 40's split) the same shape in `vex_checks`; the architecture page's rule | 446 lines, 9 files, measured |
| 50 | `chore/no-driving-port-in-composition` | the gate's rule, the reading composer's annotation and its test | 45 lines, 6 files |
| 60 | `docs/main-runs-the-chosen-subcommand-wrap` | closing block | 40 lines, 3 files |

One stack from `main`, one block per package that holds a composition implementing a driving port, then the three
development tools together, whose change is the same small one; the rule comes last, once no composition imports a
driving port. Block 10 passes 500 lines: it turns one package's entry round, which a cut would leave half one way and
half the other, and the operator keeps one operation in one block past the bounds (2026-12-07). The estimates are a
Sonnet agent's, from the files each row touches at `766f9983`, within about 60 lines for blocks 10, 20 and 40. Block
20, one package's entry like block 10, stays whole if it passes a bound; block 40, if it passes one, splits by
package. They measured the earlier draft of D3, a run handed to the command line; the block form moves the same
`except` arms into a context manager, and changes no row's decision.

## 6. Limits and scope

### Accepted limits

- Inside the command line, the call to a use case stops on its driving port's abstract method, as every driving
  adapter's does under D7 of the hexagonal spec (every use case behind a driving port, which its adapter calls); from
  `main`, each use case is built by its class.
- Past the lifecycle, go to definition still stops on three kinds of abstraction, which the lot keeps (the operator,
  2026-12-09): a driven port's method, since the core knows no adapter (Cockburn), each adapter built by its class in
  a composer; `Job`'s methods, through which the supervisor runs seven kinds of job, each built by its class in
  `CrawlComposer.jobs`; and the callbacks typed by a Protocol on the path (`EventDispatch`, `WebuiThreadBuilder`,
  `LoggerFactory`), which section 6's new backlog entry takes up.
- The rule reads the module an import names: `from <package>.application.ports import driving` and a relative import
  pass it, as they pass every `*-imports` rule; the project writes neither.

### Decisions replaced

- D7 of `agents/specs/2026-10-18-hexagonal-architecture.md`, its correction of 2026-10-18: "one driving port,
  `CrawlerRunner`, is implemented by the composition". No driving port is (D2).
- In `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, section 6: "the command line still reaches the
  composition through the `CrawlerRunner` port". It no longer does.
- C3 of `agents/specs/2026-10-22-test-tooling-and-layout.md`, which the architecture page restates (section 4):
  every hexagon's `build_command_line(...)`, and a graph built during a call "by implementing the driving port that
  makes that call". `main` builds each graph after the parse instead (D1).
- In `agents/specs/2026-10-18-hexagonal-foundations.md`, "`crawl` is implemented by the composition, because what it
  builds depends on the config the command line just read": `main` builds `CrawlerComposition` after the parse, with
  the paths, and its `run` loads the config, so no port is needed for it.
- The `PortSyncLoopRunner` row of `agents/specs/2026-10-20-five-hexagons.md`'s driving ports: port-sync runs behind no
  port (D2).
- D19 of `agents/specs/2026-10-22-names-and-other-hexagons.md`, "a `BootComposition` implements `ContainerBooter`,
  parses the variables at call time ...; the command line loses `env`": the command line parses them (D4). Its reason
  still holds: the settings are parsed in `boot` alone, so `port-sync` never meets a boot variable.

### Adjacent backlog items

- **New entry, Must be done before the next release**, in the v5 lots' ordered list before lot 5: the driving ports' and
  the use cases' names, which tell neither the interface from the implementation (`CatalogMerger`, `MergeCatalogs`) nor
  a class from a function, in a lot of their own right after this one, before lot 5, its convention settled in its
  Discuss (the operator, 2026-12-09); written by block 10.
- **New entry, Debt**: when a callback typed by a Protocol stays (a system function a test replaces, `subprocess.run`)
  and when the class it calls replaces it (a method of one of ours, `EventDispatch`), so that the IDE follows the
  program past the lifecycle; settled in its own Discuss, since a rule over every callback of the three packages that
  have them cannot be three exceptions (the operator, 2026-12-09); written by block 10.
- **Lot 5, the webui**: untouched; the reading composer's one annotation changes (block 50).
- **Lot 7, the migration guide and the docs**: no operator page changes; the contributors' architecture page is
  updated by the blocks.
- **A generic way to write the tests' stubs and spies**: the fakes of the two removed ports go, the two of the ports
  that stay move beside the other use cases' fakes; the others untouched.
- **Test quality**, **mutation testing in the gate**, **contract tests for the fakes of outside systems**, **no wait
  left unarmed in a session**, **the tests stepping the virtual loop become coroutines**, **lot 6**, **the Grype scan
  back on p2pwatch**, **multi network**, **sort the files view by first seen**, **the webui in the visitor's time
  zone**, **`merge` refuses a source whose schema is not the node's**, **adopt ty**, **a rule test naming no rule
  fails the gate**, **drop the wxWidgets build**: untouched (Corrected: but **a rule test naming no rule fails the
  gate**, deleted by block 60 with the operator's agreement, 2026-12-10: ast-grep-cli 0.51.3, the floor since
  `e19f75a8`, already exits 4 on such a test).

## Appendix A. Design, block by block

### The decisions, in detail

- **D1.** `main` is a function of `composition/main.py`, tested there; `__main__.py` reads the process's state and
  calls it, its one statement under `# pragma: no cover` as today. `main` constructs the command line, calls its
  `parse_arguments(argv)`, then `match`es the value it returns, one `case` per subcommand and a
  `case _: assert_never(command)  # pragma: no cover` (`.claude/rules/coverage.md`) (Corrected: the value is named
  `arguments`, after the `<Subcommand>Arguments` types, block 10). Each branch builds its objects inline, as
  `build_command_line` does today, and returns what the command line's method for that subcommand returns.
- **D2.** `CrawlerComposition` and `PortSyncComposition` keep their class and their tests, subclass nothing, receive
  everything in their constructor (the crawl's three paths included, which `run_crawler` took) and expose `run()`.
  `BootComposition` and `UnitCoverageComposition` go: `main` builds `BootContainer` and `CheckUnitCoverage` itself.
  The ports `CrawlerRunner` and `PortSyncLoopRunner` go with their `tach.toml` entries; `ContainerBooter` and
  `UnitCoverageChecker` stay, their use cases' ports.
- **D3.** The command line offers `parse_arguments(argv)` and one method per subcommand. A lifecycle's,
  `exit_status_of_<subcommand>()`, a `contextlib.contextmanager` as `BackoffSaver.saving` is, yields an `ExitStatus` and
  turns each error the subcommand expects, in `except` arms around its `yield` (`_crawl`'s and `run`'s verbatim), into
  its line on stderr and its `code`, leaving any other error to propagate as a crash; `main` runs the lifecycle in its
  block, the crawl under `asyncio.run` as `_crawl` does today, and returns `exit_status.code`: the shape of
  `pytest.raises`. A use case's method, named after its subcommand, receives what it needs of the parsed subcommand and,
  by keyword, the use case, typed by its driving port, and returns the exit code (the gate's `max-positional-args = 1`).
  In the crawler and the aMule container, each subcommand's method configures logging first (a lifecycle's at its
  block's entry), as `run` does today, and `parse_arguments` only parses: no method depends on another being called
  before it. The operator chose the conversion in the command line over `main` catching the errors itself, so that it is
  tested there; then the block over handing the command line the lifecycle's run, so that `main` keeps the run the IDE
  follows (2026-12-09).
- **D4.** `ContainerBooter.boot_container` takes `boot_settings: BootSettings`; `BootContainer` receives them at the
  call rather than at its construction. The command line's `boot` receives the environment and the booter, parses the
  settings with `parse_boot_settings` inside the `try` that turns a `SettingsError` into its line and exit 1, then
  calls the booter. Port-sync's variables stay read by its composition, whose objects depend on them (gluetun's URL,
  amuleapi's password), like the crawl's config.
- **D5.** The rule leaves one import to replace: `ReadingComposer` types its `shutdown_requester` parameter by the
  driving port `ShutdownRequester`; it takes the use case's class, `RequestShutdown`, which `ProcessComposer`'s
  property already returns. Its test then builds a `RequestShutdown` on the doubles of what the use case receives,
  instead of a spy of the port.

### Names

- `main`, `composition/main.py`: Python's name for a program's entry function, and Martin's for the component that
  assembles the program; `composition/command_line.py` and its `build_command_line` go, their tests renamed
  `tests/composition/test_main.py`.
- `parse_arguments(argv)`: the command line's parse, returning one value per subcommand, after argparse's
  `parse_args`.
- `<Subcommand>Arguments`, a frozen keyword-only dataclass per subcommand in the command line's module, holding its
  parsed arguments (`CrawlArguments`, `ValidateConfigArguments`, `MergeArguments`, `HealthArguments`;
  `BootArguments`, `PortSyncArguments`, ...): the adapter's own types (D8 of the hexagonal spec). Not `Command`, which
  already names an operating system's command in two packages (`CommandRunner`, `run_command`), and a use case's
  input in CQRS.
- The command line's methods, after their subcommand: `exit_status_of_crawl`, `validate_config`, `merge`, `health`;
  `boot`, `exit_status_of_port_sync`, `health`; `unit_coverage`; `bump`; `logic_free`, `template_attributes`;
  `image_claims`, `applied_claims`, `claim_coverage`.
- `ExitStatus`, what a lifecycle's block yields, its `code` read after the block: POSIX's word for a process's exit
  code, one per command line that runs a lifecycle.
- `CrawlerComposition.run` and `PortSyncComposition.run`, renamed from `run_crawler` and `run_port_sync_loop`: no
  longer a port's method, the class names what runs, as `CrawlerLifecycle.run` and `PortSyncLifecycle.run`.
- `no-driving-port-in-composition`, the gate's rule, after `no-exit-stack-in-composition`.
- No glossary row: the `lifecycle` row already says the composition runs a lifecycle, behind no driving port.

### Block 10, the crawler

- `ArgparseCommandLine(root_logger=..., cwd=...)`: `parse_arguments` parses as `run` does; `exit_status_of_crawl()`,
  `validate_config(arguments, *, config_validator)`, `merge(arguments, *, catalog_merger)` and
  `health(health_checker)` each
  configure logging, then hold what `run`'s branch and its private method held, their lines and codes unchanged: the
  crawl's block maps `_crawl`'s five `except` arms, `ShutdownDeadlineError` to its line and code 0, the four refusals
  to theirs and code 1. `run` goes.
- `CrawlerComposition(config_path=..., targets_path=..., matcher_path=..., webui_address=..., amule_api_address=...,
  env=..., root_logger=..., amule_api_timeout_seconds=...)`, `run()`; its four test modules
  (`test_crawler_composition_wiring.py`, `_clean_stop.py`, `_shutdown_bound.py`,
  `tests/integration/test_crawler_loop.py`) move the paths to the constructor.
- `composition/main.py`: `WEBUI_PORT`, `HEALTH_TIMEOUT_SECONDS` and `main(argv, *, env, cwd, root_logger,
  webui_port)`; `__main__.py` calls it.
- `CrawlerRunner`, `FakeCrawlerRunner` and their `tach.toml` entry go; `p2pwatch.composition`'s and
  `p2pwatch.adapters.driving.cli`'s entries follow their imports.
- Tests: the command line's tests raise each refusal, and the deadline's error, inside `exit_status_of_crawl()`'s
  block, check that an empty block gives code 0 and that another error propagates, and give the other methods the
  fakes they use today; `tests/composition/test_main.py` keeps
  `tests/composition/test_command_line.py`'s tests on `main`, and `test_command_line_healthcheck.py` becomes
  `test_main_healthcheck.py`, importing `HEALTH_TIMEOUT_SECONDS` from `composition/main.py`.
- `tests/fakes/composition/` goes with its one fake.
- `docs/contributing/architecture.md`: the crawler's row of the hexagons' table, the composition's paragraph
  (`composition/command_line.py`), the map's two rows, and `CrawlerComposition` out of section 4's list of the
  compositions that implement a driving port.
- `BACKLOG.md`: section 6's two new entries, the names in the v5 lots' ordered list before "Lot 5, the webui", the
  callbacks under "Debt", each linking this spec.
- `agents/reference/2026-11-04-v5-audit-instruments/migration-e2e/crawl_with_trim.py`, which the rc reruns
  (the umbrella spec's "Acceptance"): broken since the 2026-12-07 lot renamed the opener, and importing
  `build_command_line`.
  Its patch moves to `sqlite_database_connector.SqliteDatabaseConnector._open`, which opens and migrates with the
  opener's `open`'s signature, and its last lines call `main`; a first line `# Repaired for ...` as lot 4d's. Outside
  both counts; not run, like lot 4d's repair, since it needs a copy of a node.

### Block 20, the aMule container

- `ArgparseCommandLine(root_logger=...)`: `parse_arguments`, `boot(env, *, container_booter)`,
  `exit_status_of_port_sync()` (a `SettingsError` in its block: its line, code 1) and `health(api_health_checker)`,
  each configuring logging first.
- `ContainerBooter.boot_container(boot_settings)`; `BootContainer`'s settings at the call; its tests pass them there.
  The port's docstring loses its `SettingsError`, whose promise ("the first refused variable, before any change")
  moves to the command line's `boot`; its `tach.toml` entry gains `p2pwatch_amule.domain`.
- `PortSyncComposition(env=..., gluetun_url_opener=..., amule_api_url=..., amule_api_url_opener=...,
  monotonic_clock=...)`, `run()`, which parses the variables then runs the lifecycle as today; `main` calls it in
  `exit_status_of_port_sync()`'s block.
- `composition/main.py`: `AMULE_API_URL` and `main(argv, *, env, root_logger, amule_api_url)`.
- `BootComposition`, `PortSyncLoopRunner`, `FakePortSyncLoopRunner` and the port's `tach.toml` entry go, and the two
  driving ports leave the dependencies of `p2pwatch_amule.composition` and `p2pwatch_amule.adapters.driving.cli`'s
  `port_sync_loop_runner` (`exact = true` refuses an unused one); `FakeContainerBooter` moves to
  `tests/fakes/application/use_cases/`, beside `FakeApiHealthChecker`, and records the settings it receives;
  `tests/fakes/composition/` goes.
- Tests: `test_boot_composition.py`'s two tests become the command line's (`boot` hands the booter the settings its
  variables give; a refused variable prints its line, returns 1, the booter never called).
- `docs/contributing/architecture.md`: the container's row of the hexagons' table, its map row, and
  `BootComposition` and `PortSyncComposition` out of section 4's list.

### Block 30, `coverage_checks`

- `ArgparseCommandLine(package_name=...)`: `parse_arguments`, `unit_coverage(unit_coverage_checker)`.
- `composition/main.py`: `main(argv, *, cwd, temporary_directory)`, which enters
  `TemporaryDirectory(dir=temporary_directory)` around the check, builds `CheckUnitCoverage` on it and returns the
  command line's `unit_coverage`.
- `UnitCoverageComposition`, `FakeUnitCoverageChecker`'s place under `tests/fakes/composition/` go; the fake moves to
  `tests/fakes/application/use_cases/`.
- Tests: `test_unit_coverage_composition.py`'s two tests become `main`'s (the temporary directory left as found, even
  on a broken input; the report directory made in it). `tests/fakes/application/__init__.py` and
  `tests/fakes/application/use_cases/__init__.py` are created, `tests/fakes/composition/` goes.
- `tach.toml`: `coverage_checks.composition` loses `coverage_checks.application.ports.driving.unit_coverage_checker`.
- `docs/contributing/architecture.md`: `UnitCoverageComposition` out of section 4's list.

### Block 40, the development tools

(Corrected: split by package, 40 holding `amule_bump` and `template_checks`, 45 `vex_checks` and the architecture
page.)

- `amule_bump`, `template_checks`, `vex_checks`: each command line offers `parse_arguments` and its subcommands'
  methods, each `composition/main.py` a `main` building the chosen subcommand's use case alone. `build_amule_bumper`
  stays, a function its tests call, now from `main`'s `bump` branch.
- `docs/contributing/architecture.md`, section 4: the paragraph on `build_command_line` states D1 to D3 instead.

### Block 50, the gate's rule

- `ast-grep/rules/no-driving-port-in-composition.yml`, on `packages/*/src/*/composition/**/*.py` and
  `packages/*/src/*/__main__.py`: `matches: imported-module`, `regex: \.application\.ports\.driving(\.|$)`; its test in
  `ast-grep/tests/` first, then the rule.
- `ReadingComposer`'s `shutdown_requester: RequestShutdown` (D5). `test_reading_composer.py`'s fixture builds
  `RequestShutdown(FakeShutdownRequestStore(), last_resort_exit=FakeLastResortExit(on_arming=armings.append),
  last_resort_delay=...)`, as `tests/application/use_cases/test_request_shutdown.py` does, and
  `test_a_restart_requests_the_node_s_shutdown` reads the request in the store and the arming in `armings`.
- `pyproject.toml`: `code-pattern-check`'s help names the rule. `tach.toml`: `p2pwatch.composition` loses
  `p2pwatch.application.ports.driving.shutdown_requester`.

## Appendix B. Acceptance, in detail

- The shape of an entry point: each block's `__main__.py` and `composition/main.py`, read in its pull request.
- The go to definition: in `main`'s `crawl` branch, `exit_status_of_crawl` resolves to `ArgparseCommandLine`'s method
  and `crawler.run` to `CrawlerComposition.run` (pyrefly, Serena's `find_declaration`), whose body awaits
  `crawl.lifecycle.run()`, typed `CrawlerLifecycle`; the same for port-sync's branch.
- `main` before its `match`: read in each block's pull request, nothing above it but the command line's construction
  and `parse_arguments`; no test can fail on it, since none of the constructions moved has an effect.
- The rule: `ast-grep test` on its test file, which lists an import of a driving port as invalid and an import of a
  use case or a driven port as valid; `ast-grep scan` finds nothing after block 50, and finds the five imports of
  appendix C on `main`.
- No fake standing for a composition: `ls packages/*/tests/fakes/composition` finds nothing after block 30.
- The exit codes: each command line's tests, one per refusal, with the line it prints; the lines are those of
  `main` today, read in the diff of the tests (no expected line changes) (Corrected: but block 20's refused boot
  variable, checked on its whole line where its prefix was, the line printed unchanged).
- What must not change: the six packages' `tests/composition/test_main.py` (renamed from `test_command_line.py`,
  assertions unchanged), beside the `tests/test_main.py` that each package keeps for its `__main__.py`, and the
  crawler's composition tests (assertions unchanged).

## Appendix C. Facts

Measured at `766f9983`, 2026-12-09.

- **The entry points** (`git grep -n -E '\.run\(sys\.argv\[1:\]\)' -- 'packages/*/src/*/__main__.py' | wc -l`): 6,
  each calling `run` on the command line `build_command_line` returns.
- **The driving ports imported by a composition** (`git grep -n -E 'ports\.driving' --
  'packages/*/src/*/composition/*.py' 'packages/*/src/*/__main__.py' | wc -l`): 5: the bases of `CrawlerComposition`,
  `BootComposition`, `PortSyncComposition`, `UnitCoverageComposition`, and `ReadingComposer`'s `ShutdownRequester`.
- **The calls an adapter makes through those ports** (`git grep -n -E
  '\.(run_crawler|boot_container|run_port_sync_loop|check_unit_coverage)\(' -- 'packages/*/src/*/adapters/*'`): 4,
  in `argparse_arguments_line.py` of the crawler (line 151), the aMule container (53, 55) and `coverage_checks` (46).
- **The fakes of those ports**: `tests/fakes/composition/fake_crawler_runner.py`, `fake_container_booter.py`,
  `fake_port_sync_loop_runner.py`, `fake_unit_coverage_checker.py`, in their packages.
- **The tests to move** (`git grep -c -E '^(async )?def test'`): the command lines' 24 (crawler), 9 (aMule container),
  6 (`coverage_checks`), 10 (`amule_bump`), 8 (`template_checks`), 14 (`vex_checks`); `test_command_line.py`'s 10, 4,
  3, 3, 4, 4; `test_boot_composition.py`'s 2, `test_port_sync_composition.py`'s 3,
  `test_unit_coverage_composition.py`'s 2.
