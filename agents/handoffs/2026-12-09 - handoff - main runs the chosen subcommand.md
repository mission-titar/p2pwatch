# Handoff: each `main` parses its command line, then builds and runs the chosen subcommand (tier Spec)

Drafted by block 50's teammate from the block reports (#927, #928, #930, #931, #932, the collapsed "Block report" of
each pull request body) and its own; corrected by the closing block (60) with the holistic review's findings and their
exits, the lot's counts, the current state and the next step.
Spec: `agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`, decisions D1 to D5, a lot inserted before lot 5 of
`agents/specs/2026-11-04-v5-release-readiness.md`. It replaces the decisions its section 6 lists: D7's correction of
2026-10-18 in `agents/specs/2026-10-18-hexagonal-architecture.md` (`CrawlerRunner` implemented by the composition),
section 6 of `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, C3 of
`agents/specs/2026-10-22-test-tooling-and-layout.md` (`build_command_line`), the crawl's sentence of
`agents/specs/2026-10-18-hexagonal-foundations.md`, the `PortSyncLoopRunner` row of
`agents/specs/2026-10-20-five-hexagons.md` and D19 of `agents/specs/2026-10-22-names-and-other-hexagons.md`. The lot's
base is `main` at `766f9983`.

## Current state

- **The stack is open for the operator's review**: #927, #928, #930, #931, #932, #933 and the closing block's pull
  request, the runs of the first six green (`gh run list --branch <head>`, 2026-12-10).
- **Each of the six packages' `main` parses, then builds the chosen subcommand's objects alone** (D1).
  `composition/main.py`'s `main(argv, *, ...)` constructs `ArgparseCommandLine`, calls `parse_arguments(argv)`, then
  `match`es the `<Subcommand>Arguments` it returns, one `case` per subcommand building its objects by their class,
  and `case _: assert_never(arguments)  # pragma: no cover`. `__main__.py` reads the process's state and calls
  `main`, one statement under `# pragma: no cover`. `build_command_line`, `composition/command_line.py` and each
  command line's `run` are gone; their tests are each package's `tests/composition/test_main.py`.
- **No composition implements a driving port** (D2). `CrawlerComposition` and `PortSyncComposition` subclass nothing,
  receive everything at construction, the crawl's three paths included, and expose `run()`, renamed from
  `run_crawler` and `run_port_sync_loop`. `BootComposition` and `UnitCoverageComposition` are gone: `main` builds
  `BootContainer` and `CheckUnitCoverage`. `CrawlerRunner`, `PortSyncLoopRunner` and their fakes are gone;
  `ContainerBooter` and `UnitCoverageChecker` stay, their use cases' ports, their fakes moved to
  `tests/fakes/application/use_cases/`. No package has a `tests/fakes/composition/` left.
- **The command line turns each subcommand's outcome into its lines and its exit code** (D3). A lifecycle's:
  `exit_status_of_crawl()` and `exit_status_of_port_sync()`, each a `contextlib.contextmanager` yielding an
  `ExitStatus`, whose `except` arms turn each expected error into its line and its `code` (the crawl's
  `ShutdownDeadlineError` 0 and its four refusals 1; port-sync's `SettingsError` 1), any other error propagating as a
  crash; `main` runs the lifecycle in the block (`asyncio.run(crawler.run())`) and returns `exit_status.code`. A use
  case's: a method named after its subcommand (`validate_config`, `merge`, `health`, `boot`, `unit_coverage`, `bump`,
  `logic_free`, `template_attributes`, `image_claims`, `applied_claims`, `claim_coverage`) receives the parsed
  arguments and, by keyword, the use case typed by its driving port, and returns the exit code. In the crawler and the
  aMule container each method configures logging first, a lifecycle's at its block's entry; `parse_arguments` only
  parses.
- **The command line reads the boot's variables** (D4): `ContainerBooter.boot_container(boot_settings)`, and
  `boot(env, *, container_booter)` parses them with `parse_boot_settings`, a `SettingsError` becoming its line and
  exit 1, the booter never called. Port-sync's variables stay read by `PortSyncComposition.run`.
- **The gate refuses a driving port imported under `composition/` or in a `__main__.py`** (D5):
  `ast-grep/rules/no-driving-port-in-composition.yml` (`matches: imported-module`,
  `regex: \.application\.ports\.driving(\.|$)`), run by `code-pattern-check`. `ReadingComposer` takes
  `shutdown_requester: RequestShutdown`, the class `ProcessComposer.shutdown_requester` returns, and `tach.toml`'s
  `p2pwatch.composition` lost `p2pwatch.application.ports.driving.shutdown_requester`.
- **The architecture page** (`docs/contributing/architecture.md`): section 4 states D1 to D3 where it described
  `build_command_line` (block 45) and names the rule (block 50); the hexagons' table and the map follow each package
  (blocks 10, 20, 30).
- **`BACKLOG.md`** gains section 6's two entries (block 10): the driving ports' and the use cases' names, a lot of its
  own before lot 5 (Must be done before the next release); when a callback typed by a Protocol stays (Debt). It loses
  "A rule test naming no rule fails the gate", already satisfied (block 60).
- **`crawl_with_trim.py`** (`agents/reference/2026-11-04-v5-audit-instruments/migration-e2e/`), which the rc reruns:
  its patch on `SqliteDatabaseConnector._open`, its last lines calling `main` (block 10).

## Accepted limits

The spec's section 6 (the operator, 2026-12-09):

- Inside the command line, the call to a use case stops on its driving port's abstract method, as every driving
  adapter's does; from `main`, each use case is built by its class.
- Past the lifecycle, go to definition still stops on a driven port's method, on `Job`'s methods and on the callbacks
  typed by a Protocol (`EventDispatch`, `WebuiThreadBuilder`, `LoggerFactory`), the last taken up by the Debt entry.
- The rule reads the module an import names: `from <package>.application.ports import driving` and a relative import
  pass it, as they pass every `*-imports` rule; the project writes neither.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #927 | `refactor/crawler-main` | the crawler's `main`, its command line per subcommand, `CrawlerRunner` gone; the spec, the backlog's entries, `crawl_with_trim.py` | 616, 18 (560, 16) |
| 20 | #928 | `refactor/amule-main` | the aMule container's `main`, the boot's settings read by the command line, the two compositions' ports gone | 671, 20 (470, 18) |
| 30 | #930 | `refactor/coverage-checks-main` | `coverage_checks`'s `main`, the check's temporary directory opened there | 223, 13 (250, 14) |
| 40 | #931 | `refactor/dev-tools-main` | the same shape in `amule_bump` and `template_checks` | 304, 11 (465, 17 with 45) |
| 45 | #932 | `refactor/vex-checks-main` | the same shape in `vex_checks`; the architecture page's paragraph | 446, 9 (with 40) |
| 50 | #933 | `chore/no-driving-port-in-composition` | the gate's rule, the reading composer's annotation and its test | 60, 8 (45, 6) |
| 60 | (this block) | `docs/main-runs-the-chosen-subcommand-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | 152, 9 (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot outside `agents/` (`git diff --shortstat main...HEAD -- . ':!agents'`): 71 files,
  +1 498 / -1 254 at block 50's tip (2026-12-09); 75 files, +1 563 / -1 272 at block 60's (2026-12-10).
- **Past the bounds by the spec** (section 5): block 10, 616 lines, and block 20, 671 lines and 20 files, each one
  package's entry kept whole. Block 20 asked about its 20 files; the lead: open as is, section 5 covering the file
  bound too.
- **Block 40's split**: measured whole at 750 lines and 20 files, it split by package as section 5 says, into 40
  (`amule_bump`, `template_checks`) and 45 (`vex_checks`, the architecture page); section 5 carries the split as a
  correction since block 60.
- **A move counted twice**: git pairs neither `composition/command_line.py` with `composition/main.py` (under 50 %
  alike, blocks 10 and 20) nor the fake booter's move (34 %, block 20).
- **Departures, per block** (each as its report states it):
  - **10**: `MergeArguments` holds `destination` and `into: bool` rather than `output` and `into`, both optional:
    argparse requires exactly one, and the merge then needs no `None` check; `main` matches a variable named
    `arguments`, not `command`, after the `<Subcommand>Arguments` types; `test_crawler_composition_shutdown_bound.py`'s
    `_Crawling` goes, `composition.run` passed directly.
  - **20**: the refused variable's test, moved to the command line, checks each whole line on stderr instead of its
    prefix, and absorbs `test_a_variable_the_booter_refuses_is_printed_alone_and_returns_one`; the old command line
    tests' "only" assertions (boot never runs port-sync, and so on) go, one parse test per subcommand replacing them.
  - **30**: `architecture.md`'s section 4 loses its whole clause "pendant un appel, en implémentant le port pilotant
    qui le fait", block 45 rewriting the paragraph; `test_unit_coverage_is_parsed` added, as block 20's
    `test_each_subcommand_is_parsed_alone`.
  - **40**: `template_checks`' parametrized broken-input test is one test per method, each method catching
    `BrokenInputError` itself where `run` had one `try`; new parse tests and `test_bump_hands_the_bumper_its_arguments`;
    the assertions that no checker ran after a refused parse dropped, `parse_arguments` reaching none (as block 30
    dropped `check_count == 0`); the architecture page's paragraph left to 45.
  - **45**: `FakeImageClaimsChecker` and `FakeAppliedClaimsChecker` gain `broken_input_error`, as
    `FakeClaimCoverageChecker` has it, with a new parametrized broken-input test, each method catching
    `BrokenInputError` itself; each branch of `main` builds its own `OpenVexReader` and
    `FilesystemCodeScanningReporter`, which `build_command_line` shared across the three checks (D1); the tests'
    `_Checks` helper gone, `_image_claims` and `_applied_claims` typed by an `_ImageCheck` Protocol; new parse and
    handoff tests; `ran_none` dropped as in 40.
  - **50**: `FakeLastResortExit`'s `Arming` takes its `delay` positional-only (`/`), one line in a file the spec does
    not name, so that the fixture passes `armings.append` as appendix A writes it (mypy refused it, `list.append`'s
    parameter being positional-only); the fixture is three, `shutdown_request`, `armings` and `shutdown_requester`, and
    the restart's test asserts the 15 s delay armed; `architecture.md` names the rule in one sentence, which appendix A
    does not list.

## The holistic review's findings, and their exits

Over `git diff origin/main...origin/chore/no-driving-port-in-composition`
(`.reviews/main-runs-the-chosen-subcommand-holistic.md`): 0 CRITICAL, 1 MAJOR, 5 MINOR, each fixed in the closing
block (60), the default exit. The closing block found one more defect beside the MAJOR, fixed there too (below the
table).

| # | Severity | Finding | Exit |
|---|---|---|---|
| 1 | MAJOR | No test pinned that a lifecycle's block configures logging at its entry (D3): the crawl's and port-sync's logging tests read the root logger after the block, so `_configure_logging` moved after the `yield` passed every test, where in production the crawl and port-sync would run on an unconfigured root logger, every INFO line lost | fixed: `test_the_crawl_s_block_logs_at_info_with_its_logger_name_from_its_entry` and `test_port_sync_s_block_logs_at_info_with_its_logger_name_from_its_entry` assert inside the block; each asserts `len(root_logger.handlers) == 1` before reading the handler |
| 2 | MINOR | Spec claims changed after the operator's approval carried no `(Corrected: ...)`: section 5's one block 40, D1's `assert_never(command)` | fixed: section 5's rows 40 and 45, D1's and D3's "Blocks 10 to 40", D1's `arguments`, appendix A's block 40, and appendix B's "no expected line changes" (block 20's refused variable checked on its whole line) |
| 3 | MINOR | Two tests passing on their stub went unnamed: block 10's `test_health_takes_no_argument`, block 20's `test_each_subcommand_is_parsed_alone[health]` | fixed: named in the red steps' notes below, the pitfall reading (10, 20, 30, 45) |
| 4 | MINOR | `test_lot4_extra.py` read as broken by the lot | fixed: "Not validated" says it was unimportable at the base already |
| 5 | MINOR | Port-sync's crash test raised a `ListenPortError`, which port-sync's rounds never let out | fixed: `test_port_sync_lets_a_bug_escape_as_a_crash` raises `RuntimeError("a bug")` |
| 6 | MINOR | The crawler `main`'s loopback comment trailed a lone `),`; the merge branch wrote its two `free_bytes` lambdas in two shapes | fixed: the comment above `url_opener=`, as in the aMule `main`; both lambdas on one line, their parameter named `path`, as `FreeBytesMeter`'s is |

- **Adjacent defect, the MAJOR's twin for the use cases**: a use case's subcommand (`validate_config`, `merge`,
  `health`; `boot`, `health`) configuring logging after its use case passed every test, the parametrized test reading
  the root logger after the call (a probe with the crawler's `health` configuring it after its check: 49 passed). The
  operator chose tests over configuring logging in the command line's constructor, "une mauvaise idée" (2026-12-10):
  fixed in block 60. Each use case's fake calls a callback as it is called (`on_validation`, `on_merge`, `on_check`,
  `on_boot`, as `FakeForwardedPortClient.on_read`), in which one test per subcommand asserts the root logger
  configured; the parametrized test goes.

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | stubs (`parse_arguments` returning `HealthArguments()`, a block swallowing every error and setting nothing, methods returning 0): the parses (`assert HealthArguments() == CrawlArguments(...)`, `DID NOT RAISE SystemExit`); the crawl's block, each refusal `assert 0 == 1`, the deadline `assert 'Shutdown deadline elapsed' in ''`, the startup's `TimeoutError` `DID NOT RAISE TimeoutError`; the parse done, `validate_config` (`assert [] == [(PurePosixPa...node/m.yml'))]`, `assert 0 == 1`), `health` (`assert 0 == 1`), `merge` (`assert [] == [([PurePosixP...force=False))]`, each refusal `assert 0 == 2`); `main` returning 0, 12 of 14 (`assert '' == 'Config valid\n'`, `assert [] == ['GET /health HTTP/1.1']`) | the logging per subcommand failed on `ValueError: not enough values to unpack`, the test's form kept from `main`; passed on their stub: `test_crawl_exits_zero_once_its_block_ends`, whose default is 0, and `test_health_takes_no_argument`, `HealthArguments()` being the stub's value (the holistic review); `CrawlerComposition`'s paths and `run`: moved, its four test modules green, assertions unchanged |
| 20 | stubs: the parses (`assert HealthArguments() == BootArguments()`, `== PortSyncArguments()`, `DID NOT RAISE SystemExit`); boot's settings (`assert [] == [BootSettings...enabled=True)]`); a refused variable, three cases, `assert 0 == 1`; port-sync's `SettingsError` (`assert 0 == 1`, `where 0 = ExitStatus(code=0).code`); `health`, `assert 0 == 1` twice | the logging, `ValueError` as in 10; passed on the stub: the empty block's 0 and the crash's propagation, its block holding both, and `test_each_subcommand_is_parsed_alone[health]`, `HealthArguments()` being the stub's value (the holistic review); `BootContainer`'s settings at the call, `PortSyncComposition.run` and `main`: moved, their tests green |
| 30 | stubs: the command line, 13 of 14 (`assert 0 == 1`, `assert '' == 'pkg: 4 test ...r own tests\n'`, `DID NOT RAISE SystemExit`); `main`, 5 of 5 (`assert 0 == 1` three times, `DID NOT RAISE FileNotFoundError`) | `test_unit_coverage_is_parsed` passed on its stub, which returns the only value there is |
| 40 | stubs: `amule_bump`'s command line, 10 of 11 (`dockerfile_path: PurePosixPath('.') != PurePosixPath('/repo/Dockerfile')`, `assert '' == 'aMule 3.1.0 ...thing to do\n'`), its `main` 1 of 3 (`assert 0 == 1`); `template_checks`' command line 11 of 12 (`assert '' == 'filename,size_mib\n'`), its `main` 5 of 5 | passed on their stubs: `test_a_bump_prints_nothing_of_what_it_wrote`, `test_logic_free_on_logic_free_templates_prints_nothing_and_exits_0`; `amule_bump`'s `main` two others test `build_amule_bumper`, unchanged |
| 45 | stubs: the command line, 25 of 30 (`assert ClaimCoverageArguments() == ImageClaimsArguments(...)`, `assert [] == [ImageClaimsC...po/o.sarif'))]`, `assert 0 == 1`, `DID NOT RAISE SystemExit`); `main`, 3 of 4 (`assert 0 == 1`) | passed on their stubs: `test_claim_coverage_is_parsed`, the four image-check cases printing nothing and returning 0, `main`'s clean `claim-coverage` |
| 50 | the rule's four invalid cases against a stub rule matching nothing (`regex: ^$`): `[Missing] Expect rule no-driving-port-in-composition to report issues, but none found in: ...`, `FAIL no-driving-port-in-composition .....MMMM` | the test before any rule: `Configuration not found!`, not counted; the restart's test rewritten on a real `RequestShutdown`, green before and after, no behaviour changed |
| 60 | the holistic review's mutants: `_configure_logging` moved after the crawl's `yield`, `test_the_crawl_s_block_logs_at_info_with_its_logger_name_from_its_entry`: `assert 0 == 1`, `where 0 = len([])`, `where [] = <Logger root (NOTSET)>.handlers` (the 47 other tests of the command line and `main` passing); the same in port-sync's block, `test_port_sync_s_block_logs_at_info_with_its_logger_name_from_its_entry`, the same line (the aMule suite's 236 others passing); port-sync's block catching `Exception`, `test_port_sync_lets_a_bug_escape_as_a_crash`: `Failed: DID NOT RAISE RuntimeError`. The adjacent defect's mutants, `_configure_logging` moved after the use case's call, one method at a time: `test_validate_config_logs_at_info_with_its_logger_name_before_validating`, `test_merge_logs_at_info_with_its_logger_name_before_merging`, the crawler's and the aMule container's `test_health_logs_at_info_with_its_logger_name_before_checking` and `test_boot_logs_at_info_with_its_logger_name_before_booting`, each `assert 0 == 1`, `where 0 = len([])`, `where [] = <Logger root (NOTSET)>.handlers`, alone failing (crawler 141 others passed over the command line and `tests/composition`, aMule 24) | each green once restored; `main`'s comment and lambdas change no behaviour, the gate green |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader opens a package's `__main__.py` | each block's `__main__.py` and `composition/main.py`, read in its pull request; `git grep -n -E '\.run\(sys\.argv\[1:\]\)' -- 'packages/*/src/*/__main__.py'` prints nothing (block 50's tip, 2026-12-09; 6 lines at `766f9983`) |
| A reader follows `crawl` with go to definition | Serena's `find_declaration` in `main` (block 10): `exit_status_of_crawl` resolves to `ArgparseCommandLine/exit_status_of_crawl`, `crawler.run` to `CrawlerComposition/run` |
| A reader follows `port-sync` the same way | the same (block 20): `exit_status_of_port_sync()` to `ArgparseCommandLine.exit_status_of_port_sync`, `port_sync.run()` to `PortSyncComposition.run`, which builds and runs `PortSyncLifecycle` |
| What `main` does before choosing the subcommand | the six `main`s read at block 50's tip (2026-12-09): the command line's construction and `parse_arguments`, nothing else, before `match arguments:` |
| A composition module or a `__main__.py` imports a driving port | `no-driving-port-in-composition`: `ast-grep test` (4 invalid cases, 5 valid: a use case, two driven ports, a driving adapter, `from ... ports import driven`); `ast-grep scan` finds nothing at block 50's tip (the gate green); on `main`'s tree at `766f9983` (`git archive` in the scratchpad, the rule added), 5 errors: `boot_composition.py:13`, `port_sync_composition.py:13`, `unit_coverage_composition.py:12`, `crawler_composition.py:14`, `reading_composer.py:29` |
| A test of a refusal's exit code | each command line's tests (blocks 10 to 45); `ls -d packages/*/tests/fakes/composition` matches nothing (block 50's tip) |

## What must not change

| Check | Result |
|---|---|
| Every subcommand's arguments, defaults, help, lines and codes | each package's `tests/composition/test_main.py`, renamed from `test_command_line.py`, its assertions unchanged as each block's report states; block 20's refused variable now checked on whole lines |
| The crawl's run | the crawler's four composition test modules, assertions unchanged (block 10); `orchestration_integration`, 1 passed against a throwaway `p2pwatch-amule:dev` on port 14711 (block 10) |
| A refused boot variable | `boot`'s tests: its line, exit 1, the booter never called (block 20) |
| The coverage check's report directory | `main`'s two tests, from `test_unit_coverage_composition.py`: the temporary directory left empty on a broken input, now through exit 1 rather than the raised `BrokenInputError`, the report directory made in it (block 30) |
| The logging of the crawler's and the container's command lines | the per-subcommand logging tests (blocks 10, 20), which since block 60 read the root logger inside the crawl's and port-sync's block (the holistic review's MAJOR) and as each use case is called (its adjacent defect) |

## The lot's counts

- **Fixes made to a lower block: none. Cascaded rebases: none. Runs they re-triggered: none.** The holistic
  findings went to the closing block, on top.
- **Runs**, one `pull_request` run per pull request (`gh run list --branch <head>`, 2026-12-10): #927 `48418093588`,
  #928 `48420240179`, #930 `48421619166`, #931 `48424601757`, #932 `48424619627`, #933 `48426433018`, each green;
  the closing block's started at its push.
- No body called unreadable so far: the operator has not read the stack yet.

## For the next lots

- **The names lot** (`BACKLOG.md`, before lot 5): each command line's method types its use case by its driving port
  (`config_validator`, `catalog_merger`, `container_booter`, ...), so the lot's renames reach them and their fakes.
- **Lot 5, the webui**: a webui use case `ReadingComposer` receives is typed by its class, as `RequestShutdown` is;
  the rule refuses a driving port under `composition/`.
- **Lot 7**: no operator page changes (section 2).

## Pitfalls learned

- **An error caught in a `@contextmanager`'s `except` arm is swallowed** (10): the `with` statement goes on after its
  block, so a refusal raised in `exit_status_of_crawl()`'s block falls through to `return exit_status.code`.
- **The logging tests' red step was a `ValueError`** (10, 20), at `[handler] = root_logger.handlers` with no handler
  added, not an assertion; since block 60 they assert `len(root_logger.handlers) == 1` first.
- **A test reading after a call what the call's start does passes on a mutant moving it to the end** (60): a
  `@contextmanager`'s block configuring logging after its `yield` (the holistic review's MAJOR), a method configuring
  it after its use case (its adjacent defect). The logging is read inside the block, and in a callback of the use
  case's fake.
- **A parse test whose expected value is the stub's only one passes on the stub** (10, 20, 30, 45): the bare
  invocation's and the help's tests hold the parse.
- **`ast-grep test` on a test whose rule does not exist** prints `Configuration not found!` and `1 test case(s)
  matched no rule`, exit 4 (50): an error, not an assertion, so the red step takes a stub rule matching nothing.
- **The removed `PortSyncLoopRunner`'s docstring promised a `ListenPortError`** (20), which `PortSyncLifecycle`
  catches in every round; `PortSyncComposition.run`'s docstring names `SettingsError` alone, and port-sync's crash
  test raises a bug since block 60, where it raised a `ListenPortError`.
- **`FakeLastResortExit(on_arming=armings.append)` passes mypy since block 50**, `Arming`'s parameter being
  positional-only; `tests/application/steps/test_last_resort_at_run_end.py` keeps its lambda.

## Not validated

- **`crawl_with_trim.py` not run** (10): it needs a copy of a node, as lot 4d's repair; its imports resolve and
  `SqliteDatabaseConnector._open`'s signature, `(self, path, *, scripts, exclusive)`, matches its patch.
- **The Docker integration suites** but `orchestration_integration` (block 10) locally: continuous integration runs
  them on each pull request.
- **A node running the lot**: the deployed node stays stopped until v5.
- **`agents/reference/2026-11-09-v5-lot4-instruments/test_lot4_extra.py`** was unimportable at the base already: it
  imports `p2pwatch.adapters.driven.asyncio_run_state_store`, absent at `766f9983`. The lot removes
  `FakeCrawlerRunner`, which it imports too, and changes the `_command_line` helper it calls with a runner (10): a
  dated instrument the spec does not name, left as is.

## `BACKLOG.md`

Block 10 wrote section 6's two entries. Reconciled by the closing block (c): the lot ships no entry of its own, and
touches none of the others but one, found already satisfied.

- **"A rule test naming no rule fails the gate" deleted** (block 60, the operator's agreement, 2026-12-10; the spec's
  section 6 marked): ast-grep-cli 0.51.3, the floor since Dependabot's `e19f75a8` (2026-12-05), exits 4 on a test
  file whose rule id no rule declares (`Error: 1 test case(s) matched no rule.`), and 0 without it: a probe on a copy
  of `ast-grep/` with one such test, by block 60 and reproduced by the lead (2026-12-10), as block 70 of the
  2026-12-08 lot and block 50 met.

## Friction

- **Block 40 past its estimate**: 465 lines and 17 files estimated, 750 and 20 measured whole, split into 40 and 45.
- **Blocks 10 and 20 past 500 lines** by the spec's choice, each move of `command_line.py` counted twice.
- **Block 60 past its estimate**, within both bounds: 40 lines and 3 files estimated, 152 and 9 measured, the
  holistic findings' tests, the adjacent defect's five fakes and tests, and the backlog's deletion.

## Next step

The operator reads the stack, #927 to the closing block's pull request, and merges it with `gh stack merge --rebase`,
the lead first rebasing it onto `main` if it moved. A release is the operator's decision, v5 planned after lots 5 to
7. Then the lot of the driving ports' and the use cases' names (`BACKLOG.md`), its convention settled in its Discuss;
then lot 5 of the v5, the webui.
