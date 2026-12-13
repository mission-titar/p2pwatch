# Handoff: a callback typed by a Protocol only where the other side is not our code (tier Spec)

Drafted by block 150's teammate from the block reports (#944, #945, #947 to #962, the collapsed "Block report" of
each pull request body) and its own; corrected by the closing blocks' teammate (155 and 160) with the holistic
review's findings and their exits, the lot's counts, the current state and the next step.
Spec: `agents/specs/2026-12-11-callback-protocols.md`, decisions D1 to D7, shipping `BACKLOG.md`'s "A callback typed by
a Protocol only where the other side is not our code" (Debt), entered by section 6 of
`agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`. It replaces the decisions its section 6 lists:
`.claude/CLAUDE.md`'s "what it tunes is a parameter, a port or a callback `Protocol`", block 87 of
`agents/specs/2026-12-05-composition-read-top-to-bottom.md` and A3 of `agents/specs/2026-10-25-fake-contract-tests.md`
(the run state's change scheduled on the loop), D4's "each opening returns a scope" and "Names" (`LoggerFactory`,
`AppScope`) in `agents/specs/2026-12-07-composition-composers-and-connection-scopes.md`, and
`.claude/rules/persistence.md`'s "`SqliteDatabaseConnector` opens every connection". The lot's base is `main` at
`d050a7f0`, which `origin/main` still is (2026-12-13).

## Current state

- **The stack is open**, stack #946: #944 (10), #945 (20), #947 (25), #948 (30), #949 (35), #950 (40), #951 (50), #952
  (60), #953 (70), #954 (75), #955 (80), #956 (90), #957 (100), #958 (110), #959 (120), #960 (130), #961 (140), #962
  (150), then 155 and 160, opened with this handoff. Runs (`gh run list --branch <head>`, 2026-12-13), one per branch,
  each `success`: `48867743983` at `b0ce0d2d`, `48872308024` at `e20e9b03`, `48877184178` at `7d376e22`, `48902675464`
  at `e9f5e9a3`, `48902686465` at `48572f6e`, `48973533567` at `db87f5bd`, `48974332848` at `956b9c85`, `48975431508` at
  `2fc3cbfc`, `48994641798` at `a1761d6a`, `48995827313` at `851fa1b7`, `49006579283` at `63a322e6`, `49007648692` at
  `b2f42c58`, `49008885618` at `9ccc732a`, `49010267689` at `a3a88230`, `49011396234` at `202d8e21`, `49012684329` at
  `ff77b917`, `49014994259` at `6bbdf3e6`, `49015972176` at `3056d79a`.
- **The holistic review's fixes split in two blocks**: the closing block measured 297 lines and 36 files against
  block 150's tip, past the file bound; cut at `d319d883`, block 155 (`refactor/review-design-and-names`, 205 lines,
  19 files) holds the operator's three choices and the review's names, and the closing block 160 (92 lines, 17 files)
  the review's other fixes, `BACKLOG.md` and this handoff. The operator accepted a 20th block, past the lot's 19
  ("reco ok", 2026-12-13).
- **31 callbacks of `src` typed by a `Protocol` at the base, 13 at the tip, all in adapters** (appendix C's C1), each
  typing a function that is not ours: `CommandRunner` (three), `AccountFinder`, `OwnerChanger` (two), `_MallocTrim`,
  `DumpTracebackLater`, `CancelDumpTracebackLater`, `Linker`, `SqlFunction`, `TransportFactory`, `AppriseFactory`.
- **Dispatching an event is a driven port** (D3, blocks 10 and 20): `EventDispatcher.dispatch(event)`, synchronous,
  "the event's log line, node metrics and notification are left before it returns", taken as `event_dispatcher` by
  `CrawlerLifecycle` and the 10 steps that dispatch. `ObservabilityEventDispatcher`
  (`adapters/driven/observability/observability_event_dispatcher.py`) implements it on `Logger`, `NodeMetricWriter`
  and `PendingNotificationWriter`. The outbox became a store, `AsyncioPendingNotificationStore`
  (`record_pending`, `set_send_ended`, `read_oldest`, `wait_until_pending`), waiting on its own `asyncio.Event` per
  destination; `WakeSubject.NOTIFICATION` is gone. The tests' spy is `FakeEventDispatcher`, the supervisor's raising
  dispatches one stub, `FakeRefusingEventDispatcher(refused=..., refused_kind=...)`.
- **No method of `application/` is `async` without awaiting** (block 25), but `LastResortAtRunEnd.__aenter__`,
  `__aexit__` and `StallWatch.run_once`, which their interfaces require: the five methods whose only `await` was the
  dispatch became synchronous, and the callers left with nothing to await after them, 43 tests with them, three
  `test_nothing_is_awaited_*` held by the type removed.
- **The webui's thread is a driven port** (D2, blocks 30, 35 and 155): `WebuiThread` (`is_alive()`,
  `async relaunch()`), implemented by `UvicornWebuiThread`, built on its first thread, started, beside
  `UvicornServerThread` in `adapters/driven/uvicorn_webui/`. `serving_webui(app_scope, *, address, ...)`, an async
  context manager function of that module, starts the first thread, yields the instance and stops the latest at its
  exit; `ProcessComposer.webui_thread()` returns it, which the composition enters. `AppScope` is an abstract class of
  that package, `open_app()`, which `ProcessComposer` implements (its `reading_app` renamed). `ServedWebui`,
  `serve_webui`, `WebuiThreadBuilder`, `WebuiThreadAlive` and `WebuiRelaunch` are gone; `FakeWebuiThread` and
  `FakeAppScope` are the tests' doubles.
- **The ticker runs a block** (blocks 40 and 155): `Ticker.ticking(progress_line, *, period)`, a context
  manager calling `ProgressLine.report(elapsed=...)`; `ProgressLine` is a port of its own
  (`application/ports/driven/progress_line.py`), the SQLite adapter's four `_<Kind>ProgressLine` its subclasses,
  `FakeProgressLine` the tests' spy.
- **The free space meter takes its directory** (blocks 50 and 60): `FreeSpaceMeter.free_bytes(directory)`; the
  decider takes `output_directory: PurePath`; the copier and the connector take the meter and measure `path.parent`.
  `FreeBytesMeter` and `FakeFreeBytes` are gone, `FakeWalMeasuringFreeSpaceMeter` added.
- **The shutdown request is set at once** (block 70): `AsyncioShutdownRequestStore()` takes no loop, its predicate set
  in the call from any thread or signal handler, its wait woken on the waiting loop; the connector reads
  `ShutdownRequestReader.is_shutdown_requested`, which `set_progress_handler` receives. `ShutdownCheck`,
  `PosixProcess.is_signalled`, `FakeRecordingEventLoop` and `ProcessComposer`'s `loop` are gone. Block 75 removed
  `FakeShutdownRequestStore`: the tests build the store, and the virtual loop drains its own wake-up socket. The
  closing block holds the store's order against a lost wake by a test making the request at each line of the wait's
  start.
- **A scope class per kind of connection** (D4, blocks 80 and 155): `ConnectionScope` is abstract, `_open()`;
  `MigratedReadWriteConnectionScope`, `ReadOnlyConnectionScope`, `InterruptibleReadOnlyConnectionScope`,
  `InMemoryConnectionScope` in the connector's module. `CopyConnector(ABC)` (`interruptible_reader(path)`) in the
  copier's module, which the connector implements; `ReaderConnector` and `Opening` are gone. The copier receives
  `link: Linker` from the composition (`os.link`).
- **The remaining callbacks of `src`** (blocks 90 and 100): `NumericAttribute` (`domain/matching/config.py`) and a
  `match` in the matcher, `AttributeExtractor` and `READERS_BY_ATTR` gone; the config's reads in
  `problems_kept_in(problems)` blocks, `_refused_with` at the end; the command lines' `_under_cwd` methods;
  `_FaulthandlerTimer` held by `FaulthandlerExitTimer` and `_Beat`, the timer passing `file=` itself; the crawl
  composer writes `StdlibLogger(<Step>.__module__)`, its tests reading `caplog` (D5).
- **The tests' helpers** (D6, blocks 110 to 140 and 160): `WriteRefusal(ABC)` and `SqliteWriteRefusal`, the
  18 fixtures named `write_refusal`; `ConnectionPreparation(ABC)`; the others an abstract class, a `with` block or a
  `match` on a `Literal`, each `match` ending on `case _:  # pragma: no cover` and `assert_never`, each parametrization
  over a `Literal` reading `get_args`. C2 at the tip: the 4 that stay (`ConnectionHandler`, `Scenario`,
  `_LoopFactory`, `EnterClient`), 13 under `tests/fakes`, against 28 and 14 at the base.
- **The gate holds it** (D7, blocks 150 and 160): `ast-grep/rules/no-protocol-outside-adapters.yml`, scope
  `packages/*/src/**/*.py` but `packages/*/src/*/adapters/**/*.py`, refuses a class whose bases hold `Protocol`,
  `typing.Protocol`, `typing_extensions.Protocol` or `Protocol[...]`; `no-protocol-base` shares the regex. Ruff's ban
  on `Callable` says "Reach our code by its class or an abstract class; a function that is not ours takes a callback
  Protocol, in an adapter." `.claude/CLAUDE.md` has the new hard rule, `docs/contributing/architecture.md` section 4
  names the rule.
- **The operator sees two logger names change** (section 2): the dispatcher's,
  `p2pwatch.adapters.driven.observability.observability_event_dispatcher` (in `docs/migration-4x.md`, block 20), and
  the webui thread's three lines, `p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread`, which the guide
  lists nowhere.

## Accepted limits

The spec's section 6:

- Inside an adapter, the gate does not tell our code from another's: only the review does.
- A `Protocol` imported under another name passes the gate (the closing block): the rule reads the base as written;
  each rule's note names it the review's.
- The tests are outside the rule: the fakes' 13 hooks until the stubs and spies lot, and the 4 helpers whose other
  side is asyncio, pytest-asyncio, `AsyncExitStack` or a child interpreter.
- Nothing holds that a method of `application/` declared `async` awaits something (`RUF029` skips methods); block
  25's walk is run by hand.
- Behind a driven port or an abstract class, go to definition stops on the abstract method; "find implementations"
  lists the implementations.
- Inside a `with` block written with `contextlib.contextmanager`, the call to the body is the standard library's.

## The operator's decisions during Act and Wrap

Each marked `(Corrected: ...)` in the spec, but block 75's, which the approved spec holds:

- **Block 10 past the line bound**, 613 lines, waived ("dérogation ok", 2026-12-11; `b0ce0d2d`).
- **Block 25 inserted**, block 20's adjacent defect, the five methods left `async` without an await and their cascade
  ("reco ok", 2026-12-11; `1bd52857`).
- **Block 30 split into 30 and 35** at 710 lines and 21 files (`de8ab9eb`, the unsplit commit), block 35 waived past
  the line bound, 668 lines ("reco ok", 2026-12-11; `48572f6e`). D2's blocks read 30, 35, 70, 80.
- **Block 40's `Progress` in a port file of its own**, `tests/test_port_files.py` holding one abstract class per port
  file, and the ticker contract's three other tests naming `run` renamed to the block's wording (2026-12-12;
  `5963ede6`).
- **Block 70 removes `ProcessComposer`'s dead `loop`**, past the file bound, waived (2026-12-12; `16c479fb`).
- **Block 75**, the shutdown request's fake removed: an adjacent defect found in Discuss, agreed on 2026-12-11, its
  number taken between 70 and 80.
- **Block 80's tests go through the real connector**, no test subclass of `ConnectionScope` or `CopyConnector`, and
  `test_the_latest_copy_is_read_through_the_reader_connector_given` removed ("reco ok" for option B, 2026-12-12;
  `68b064ff`).
- **The holistic review's three choices** ("ok" to the lead's three proposals, 2026-12-13): `UvicornWebuiThread`
  built on its first thread, served by `serving_webui` (blocks 30 and 35's correction; `0b916783`);
  `CopyConnector.read_only` renamed `interruptible_reader` (block 80's); `Progress` renamed `ProgressLine` (block
  40's) (`cac17155`). The regex's aliased import an accepted limit (section 6, block 150's correction; `a31a3d26`).
- **The closing block cut in two**, 155 below 160, the stack accepted at 20 blocks ("reco ok", 2026-12-13).
- At the spec's approval: rows 20 (44 files) and 110 (20 files) waived past the file bound.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #944 | `refactor/pending-notification-store` | the outbox behind a store; the spec | 613, 16 (400, 16) |
| 20 | #945 | `refactor/event-dispatcher-port` | the event port, the dispatcher an adapter | 461, 44 (480, 44) |
| 25 | #947 | `refactor/steps-without-await-synchronous` | the steps' methods without an await made synchronous | 262, 19 (238, 18) |
| 30 | #948 | `refactor/webui-app-scope` | the webui's app scope, the server thread's package | 61, 12 (with 35: 370, 17) |
| 35 | #949 | `refactor/webui-thread-port` | the webui thread's port, its adapter | 668, 15 |
| 40 | #950 | `refactor/ticker-block` | the ticker's block and its progress class | 230, 14 (240, 14) |
| 50 | #951 | `refactor/free-space-meter-directory` | the free space meter takes the directory | 120, 14 (130, 10) |
| 60 | #952 | `refactor/sqlite-free-space-meter` | the SQLite adapter measures through the meter | 133, 13 (130, 10) |
| 70 | #953 | `refactor/shutdown-request-at-once` | the shutdown request set at once, read by the connector | 196, 21 (210, 16) |
| 75 | #954 | `test/fake-shutdown-request-store-removed` | the tests take the store, its fake goes | 123, 17 (110, 15) |
| 80 | #955 | `refactor/connection-scope-subclasses` | a scope class per kind of connection, the copier's reader | 478, 13 (360, 17) |
| 90 | #956 | `refactor/matcher-config-command-line-callbacks` | the matcher's attributes, the config's reads, the command lines' paths | 264, 9 (170, 9) |
| 100 | #957 | `refactor/exit-timer-and-loggers` | the exit timer's beat, the composition's loggers | 180, 10 (220, 8) |
| 110 | #958 | `test/write-refusal-class` | the store contracts' write refusal | 101, 20 (120, 20) |
| 120 | #959 | `test/callback-helpers-other-packages` | the helpers of `amule`, `coverage_checks`, `vex_checks` | 262, 8 (145, 8) |
| 130 | #960 | `test/callback-helpers-crawler-persistence` | the crawler's SQLite tests' helpers | 241, 8 (200, 7) |
| 140 | #961 | `test/callback-helpers-crawler` | the crawler's other tests' helpers | 341, 8 (205, 10) |
| 150 | #962 | `chore/no-protocol-outside-adapters` | the gate rule, `.claude/CLAUDE.md`, the architecture page, `BACKLOG.md` | 51, 6 (80, 7) |
| 155 | opened with 160 | `refactor/review-design-and-names` | the holistic review's design choices and names | 205, 19 (none: added in Wrap) |
| 160 | (closing) | `docs/callback-protocols-wrap` | the holistic review's other fixes, `BACKLOG.md`, this handoff | 92, 17 (120, 19) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5.
- **Past the bounds, each waived** (above): 10 (613 lines: git pairs neither move, the outbox's tests re-indented as
  the contract's methods), 20 (44 files), 35 (668 lines, 426 and 14 files paired with `-M30%`; the spec's correction
  says 363 and 13 with `-M10%`), 70 (21 files), 110 (20 files). The closing block, past the file bound at 36 files, was
  cut in two (155 and 160), not waived.
- **Adjacent defects fixed in place**:
  - **10**: the map row "Observabilité" of `architecture.md` section 12 named the deleted `notification_outbox.py`.
  - **20**: the docstrings of `notifier.py` and `apprise_notifier.py` naming the dispatch step as the sender,
    `InMemoryNodeMetricStore`'s "every dispatch is awaited", a typo ("a iteration").
  - **70**: `ShutdownRequestWriter`'s and `RequestShutdownService`'s docstrings, false once the request is set in the
    call.
  - **80**: the copier's `link` default, as the spec states. Probed and dismissed: the read-only opening does not
    close its connection when a pragma after `connect` fails, but no path reaches it (`connect` refuses a directory or
    a missing file, the pragmas succeed on a junk file).
  - **130**: the three step-count tests passed when the counter counted nothing (`abs(0 - 0) <= 0 // 10`), on the base
    as on the tip; `_counted_steps` asserts its count is not zero.
  - **160**: `no-protocol-base` takes `typing_extensions.Protocol` with the lot's rule, the two sharing their regex.
- **Adjacent defects asked**: block 20's five `async` methods (block 25), the composer's `loop` (block 70).
- **Departures, per block** (each as its report states it):
  - **10**: none in the design. "Outbox" stays in prose, in `empty_the_outbox` and in the tests' locals.
  - **20**: `CrawlComposer.event_dispatcher` annotated by the adapter's class, the composition not importing the port;
    the parameters named `event_dispatcher` everywhere (`health_event_dispatcher` in `build_cycle`), the tests' locals
    keeping `dispatch`; `FakeRefusingEventDispatcher.refused_kind: type[object] = object`, `Event` being a union;
    `tach.toml`'s steps lose `node_metric_writer`.
  - **25**: none.
  - **30**: `_scope_failing_at_its_entry` becomes `_AppScopeFailingAtItsEntry(AppScope)`; `vulture_whitelist.py`'s
    `should_exit` path follows the move.
  - **35**: the moved tests observe the adapter from outside, the builder gone (`FakeAppScope`'s record, a free port
    probed, a port held elsewhere, a test-local `AppScope` to cut a relaunch while its thread binds);
    `ProcessComposer.crawl` takes `webui_thread: WebuiThread`, which the spec names for the crawl composer alone;
    `test_process_composer.py`'s `_composer` gains a `webui_address`.
  - **40**: the two corrections above (the operator's).
  - **50**: the lambdas keep each site's parameter name (`directory`, `path`), where the spec writes `path`; the
    config's `output_directory` stays a `str`, wrapped in `PurePath` by the composer.
  - **60**: `_NoFreeByteMeasuringTheWal`, which the spec's inventory missed, becomes `FakeWalMeasuringFreeSpaceMeter`
    in the fakes; the copier test's `_unmeasurable` becomes `FakeBrokenFreeSpaceMeter()`.
  - **70**: the contract's existing `test_a_shutdown_request_is_read` loses its `asyncio.sleep(0)`, rather than a test
    added beside a weaker twin; `ProcessComposer.shutdown_request_store` loses its docstring about the loop.
  - **75**: none; the selector keeps its own keys by `key.fd`, marked by `mark_registered_as_own()`.
  - **80**: the tests through the real connector (the operator's); the scopes come before the connector in the module,
    Python 3.13 evaluating return annotations at definition; names: `connector`, `_connect_read_only(path)`, `_open`
    and `_open_and_migrate`.
  - **90**: `test_matchers.py` reads its expected values from a dict, `getattr` being refused by
    `no-dynamic-attribute`; `test_matcher_config_schema.py`'s `test_every_attribute_the_engine_reads_is_accepted`,
    which imported `READERS_BY_ATTR`, parametrizes over `get_args(NumericAttribute.__value__)`.
  - **100**: one test added, `test_the_timer_writes_the_stacks_to_fd_2`, which appendix A does not name;
    `tach.toml`'s composition loses the `Logger` port.
  - **110**: the 18 fixtures renamed `refuse_writes` to `write_refusal`, the lead's answer by D3 of
    `agents/specs/2026-12-10-use-cases-and-services.md`; `_WritesFail` keeps its name, a `WriteRefusal`.
  - **120**: the amule clock contract asserts `time_followed(after) - before`, where it asserted a fixture's elapsed
    time; the image check tests take `command`, their ids unchanged; no `assert_never` arm in the test modules (block
    160 adds it).
  - **130**: `test_sqlite_database_connector.py`'s `_FillUpThenMoveAway` subclasses `ConnectionPreparation` (an
    eighth file); the two contracts' `match` end with `case _:  # pragma: no cover` and `assert_never`.
  - **140**: the faulthandler double holds its timer as the attribute `exit_timer` (11 calls lose their `()`); the
    jobs take `crawl: "_Crawl"`, a quoted forward reference; `_StoppedCore`'s fields `field(init=False)` without
    default.
  - **150**: none; the rule's `note:` gives D1's reason, the architecture page's sentence is a bullet of its own in
    section 4, and the backlog entry names the hooks without their count.
  - **155**: the composer's wake test starts its wait before the request, where the review kept the request first (a
    wait then returning at once); `ticking`'s parameter and the four SQLite progress classes follow `ProgressLine`.
  - **160**: the MAJOR's test drives `sys.monitoring`, not `sys.settrace`, which would replace coverage's tracer; the
    alias limit is named in both rules' notes; `test_main.py`'s spoilers keep their tuples, each paired with its reason.

## The holistic review's findings, and their exits

`.reviews/callback-protocols-holistic.md`, over `git diff origin/main...origin/chore/no-protocol-outside-adapters`
(merge base `d050a7f0`, top `3056d79a`): 1 MAJOR, 11 MINOR, no CRITICAL. Every finding fixed, in block 155
(`cac17155`, `0b916783`, `d319d883`) or in the closing block 160 (`19d6127f`, `777a5b08`, `78d11f60`, `a31a3d26`,
`044c7692`), but one, whose aliased import is an accepted limit.

| Finding | Exit |
|---|---|
| MAJOR: nothing held the store's order against a lost wake, the suite passing with its two statements swapped | Fixed (`19d6127f`): `test_a_request_between_two_lines_of_the_wait_s_start_wakes_it`, the request made at the wait's first, second and third line through a local `LINE` event of `sys.monitoring`; on the swapped order, case `[2]` fails |
| `catalog_reevaluator.py:80`'s comment, and its test helper's, give a reason block 70 made false | Fixed (`777a5b08`): the yield lets the loop watchdog's beat run through a long pass |
| `test_process_composer.py:108` hollowed by block 70 | Fixed (`0b916783`): `test_a_shutdown_requested_on_another_thread_wakes_the_run_s_wait`, the wait begun before the request, no `suppress` |
| `UvicornWebuiThread` usable only once entered (temporal coupling) | Fixed (`0b916783`), the operator's choice: `serving_webui` |
| The rules' regex misses `typing_extensions.Protocol` and an aliased import | `typing_extensions` fixed in both rules (`a31a3d26`); the aliased import an accepted limit, the spec's section 6 and the rules' notes |
| The connector's `read_only` returns the interruptible scope beside `reader`'s plain one | Fixed (`cac17155`), the operator's choice: `CopyConnector.interruptible_reader` |
| This handoff's corrections (runs, per-package collection, appendix B's `AppScope`, the MAJOR in "Not validated") | Fixed here; appendix B's `AppScope/open_app` line takes a `(Corrected: ...)` in the spec |
| `test_faulthandler_exit_timer.py`'s double named as `src`'s `_FaulthandlerTimer` | Fixed (`d319d883`): `_RecordingFaulthandler` |
| Test names and prose naming removed callbacks (the ticker's "operation", the composer's `reading_app`, the dispatch step) | Fixed (`cac17155`, `0b916783`, `d319d883`) |
| The tests' `match` helpers written two ways, two parametrizations listing a `Literal` again | Fixed (`78d11f60`): every helper ends on `assert_never`, every parametrization over a `Literal` reads `get_args`, `test_main.py`'s spoilers aside, each paired with its reason |
| `Progress` read as an amount beside `ActivityProgress` | Fixed (`cac17155`), the operator's choice: `ProgressLine` |
| Two docstrings cite a document they do not name | Fixed (`777a5b08`): both parentheses dropped |

## The tests watched failing

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | the contract's tests against a stub store: 4 of 6 on their assertion (`assert ([], []) == ([PendingNoti... ordinal=1))])`, `assert False`, `assert not True` twice); `test_the_wait_returns_at_once_while_it_holds_an_entry` against a second stub consuming one event: `assert False` | `test_a_notification_for_no_destination_holds_no_entry` never red, any store recording nothing passing it |
| 20 | the dispatcher's tests with their `await`s dropped while `dispatch` was `async`: 14 of 15, e.g. `assert [None, None] == [None, Pendin..., ordinal=1))]` | one of the 14 on an `IndexError`, not its assertion |
| 25 | none, a refactor; mypy reported 58 `await` errors in 4 test files once `src` changed | |
| 30 | none, a move and a rename | |
| 35 | the 8 moved tests against a stub `UvicornWebuiThread`, each on its assertion (`assert False` where `False = is_alive()`, `assert [] == [('enter', ...)]`, `DID NOT RAISE CancelledError`) | |
| 40 | the contract and `test_threading_ticker.py` against a stub `ticking` (`assert False` where `False = wait_for(3)`), the connector's shutdown tests (`DID NOT RAISE OpeningInterruptedError`) | two contract tests pass on a bare `contextmanager` |
| 50 | against a stub meter returning 0 and a decider measuring `PurePath()`: `DID NOT RAISE InaccessiblePathError`, `assert 14371102720 <= 0`, `assert [PurePosixPath('.')] == [...]` | `test_the_free_bytes_are_a_count` passes on 0 |
| 60 | none, a type swap | |
| 70 | the contract's read without `sleep(0)` on the old store: `assert False is True`; the waits on a store scheduling no wake: `TimeoutError` | |
| 75 | `test_a_wake_through_call_soon_threadsafe_runs_at_the_same_virtual_time` on the old selector: `AssertionError: I/O is ready, which a virtual wait would skip past` | the refusal of other I/O pinned, green before |
| 80 | `DID NOT RAISE OperationalError` (the interruptible read-only scope), `'the scope of reader(...)' != 'the scope of read_only(...)'`, `assert [] == [PosixPath(...)]` (the copier's `link`) | the copier's interruption checked by a mutation |
| 90 | none, restructurings; mutations of `_attribute_of` and of `_refused_with` fail 2 and 20 tests | |
| 100 | `test_the_timer_writes_the_stacks_to_fd_2`: `assert [None, None] == [2, 2]` | three mutations (the cancel's guard, a logger's name, a debug line) each failed a test |
| 110 | an empty `refuse_writes()` in both implementations: 15 failed, `DID NOT RAISE StoreError` | |
| 120 | none, the helpers converted; a break per helper failed its tests (the clocks halving each sleep, `switch_context` removed) | |
| 130 | none, the same; a break per helper (12 listed in #960) | |
| 140 | none, the same; a break per helper, the compose smoke's under Docker Desktop | |
| 150 | the rule's 6 invalid cases against a stub rule matching no class: `FAIL no-protocol-outside-adapters  .....MMMMMM`, `[Missing] Expect rule no-protocol-outside-adapters to report issues, but none found in: ...` | green with the rule, `...........` |
| 155 | the webui thread's 8 tests against a stub `serving_webui` yielding an instance on an unstarted thread: 7 on their assertion (`assert False` where `False = is_alive()`, `assert [('enter', 'webui')] == [...]`, `DID NOT RAISE CancelledError`); the composer's wake test on two mutations (the service writing another store, the store scheduling no wake): `TimeoutError` each | the renames have no red step |
| 160 | the lost wake's test on the store's two statements swapped: `[2]` fails, `TimeoutError` (the wait never returns), `[1]` and `[3]` pass; the rules' new cases against the old regex: `FAIL no-protocol-base  .........M.....`, `FAIL no-protocol-outside-adapters  .......M....` | the `assert_never` arms and the docstrings have no red step |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader follows a step's event | block 20; "find implementations" on `EventDispatcher/dispatch` (below) |
| A reader follows the webui's relaunch from its watch | block 35; `WebuiThread/relaunch` (below) |
| A reader follows a connection's opening | block 80; `ConnectionScope/_open` (below); `git grep -n -E "\((ConnectionScope\|CopyConnector)\)" -- packages` lists the four scopes and the connector |
| A migration's progress line, a database's shutdown check, the copier's reader, the webui's app | blocks 40, 70, 80, 30; `AppScope/open_app` listed `ProcessComposer` and `FakeAppScope` at block 35, and four by the class bases at block 150's tip (the review): `_AppScopeFailingAtItsEntry` and `_OpeningsHeldAfterTheFirst` too, two test-local subclasses; all four (below) |
| The composition's loggers, the matcher's attributes, the config's reads, the command line's paths | blocks 100, 90; `git grep -nw` finds no `LoggerFactory`, `AttributeExtractor`, `FileRead`, `CwdResolver` outside the dated directories |
| A callback `Protocol` written in `src` outside an adapter | `no-protocol-outside-adapters` (blocks 150 and 160): its test, and the probes below |
| One written in an adapter | passes the rule (the probes) |
| What must not change | below |

- **The probe of the rule's scope** (block 150; `ast-grep test` ignores `files:` and `ignores:`): `git archive` of
  `b1cb7f6e` extracted in the scratchpad, a callback `Protocol` added in `p2pwatch/domain/`, `application/`,
  `composition/` and `adapters/driven/`; `ast-grep scan --globs '!agents/reference/**'` there: exit 1,
  `3 error(s) found in code.`, the domain's, the application's and the composition's, none in the adapter. On the tree
  the scan prints nothing, exit 0.
- **The closing block's probe**, the same on `git archive` of `a31a3d26`: a `class Tick(typing_extensions.Protocol)`
  in `composition/` and in `adapters/driven/`, and a `from typing import Protocol as P` then `class Tick(P)` in
  `composition/`: exit 1, `1 error(s) found in code.`, the composition's `typing_extensions` one alone.

## Appendix B at the closing block's tip

- **C1** (`grep -rn --include='*.py' -E '^class [A-Za-z_]+(\[[^]]*\])?\(.*Protocol' packages/*/src`): 13 lines, each
  under `/adapters/` (31 at the base; 23 after block 40, 22 after 60, 21 after 70, 19 after 80, 15 after 90, 13 after
  100).
- **C2** (the same on `packages/*/tests`, `| grep -v /tests/fakes/ | grep -v test_fake_files.py`): the 4 that stay;
  13 under `tests/fakes` (28 and 14 at the base; 27 after 110, 20 after 120, 13 after 130, 4 after 140).
- **Block 25's walk** (`python3 -I async_without_await.py $(git ls-files 'packages/*/src/**.py')`, 449 files, at
  `3056d79a`): under `application/`, `LastResortAtRunEnd.__aenter__`, `LastResortAtRunEnd.__aexit__`,
  `StallWatch.run_once`, nothing else (8 at `e20e9b03`, 4 at block 25's tip and at 30's, 3 from 35's); the closing
  block adds no `async def` under `application/` (`git diff 3056d79a HEAD -- 'packages/*/src/*/application/**'`).
- **The rule**: `ast-grep test` passes (27 rules), the probes above, `ast-grep scan` clean.
- **The logger names**: `git diff origin/main...HEAD -- docs ':!docs/contributing' deploy` prints one changed line,
  `docs/migration-4x.md`'s dispatcher name.
- **"Find implementations"** (Serena's `find_implementations`, pyrefly), run by the lead at `056273cf` once the
  operator had reconnected Serena (2026-12-13): `EventDispatcher/dispatch` gives `ObservabilityEventDispatcher`,
  `FakeEventDispatcher`, `FakeRefusingEventDispatcher`; `WebuiThread/relaunch` `UvicornWebuiThread`, `FakeWebuiThread`;
  `ConnectionScope/_open` the four scopes; `ProgressLine/report` `_MigrationsProgressLine`, `_ReclaimProgressLine`,
  `_CopyProgressLine`, `_ComparisonProgressLine`, `FakeProgressLine`; `ShutdownRequestReader/is_shutdown_requested`
  `AsyncioShutdownRequestStore`; `CopyConnector/interruptible_reader` `SqliteDatabaseConnector`; `AppScope/open_app`
  `ProcessComposer`, `FakeAppScope` and the two test-local subclasses. On `main`, `EventDispatch/__call__` gave `[]`
  (C3). Blocks 10, 20, 35, 40, 50 and 60 each found Serena's index blind to the files they created or edited outside
  it, until a reconnect.
## What must not change

| Check | Result |
|---|---|
| Tests collected, crawler (`-m ''`) | 3237 at the base (the previous lot's handoff, at `a95a2e50`); 3236 after 10 (`test_a_notification_left_wakes_the_notifier_s_job` removed, `..._wakes_nothing_and_holds_no_entry` renamed `test_a_notification_for_no_destination_holds_no_entry`, five moved to the store's contract); 3233 after 25 (the three `test_nothing_is_awaited_*`); 3233 after 35 (the 39 names of the four modules unchanged); 3231 after 40 (`test_run_returns_what_its_operation_returns`, run by two subclasses); then `test_each_cycle_measures_the_output_directory` added (50), one swapped for one (70), `TestFakeShutdownRequestStore`'s 5 removed and 2 added in `test_virtual_time.py` (75), one swapped for one (80), `test_attr_between_unknown_attr_raises` removed and one test parametrized in three (90), `test_the_timer_writes_the_stacks_to_fd_2` added (100); 3231 at 110's both ends, at 140's, 150's and 155's; 3234 at 160's (below) |
| Tests collected, other packages | amule 237, coverage_checks 72, vex_checks 136, identical at block 120's both ends and from the base to the closing block's tip; vex_checks unchanged by 90 |
| The per-package collection from the base to the lot's tip (appendix B) | The review's, at `d050a7f0` and `3056d79a`, each tree on its own `src`: crawler 3237 to 3231, every difference appendix A's (removals, moves, the three ticker renames, `test_each_attr_reads_its_candidate_field` split in three) or a reported addition (`test_each_cycle_measures_the_output_directory`, `test_a_shutdown_requested_interrupts_a_read_only_scope_s_statement`, `test_the_timer_writes_the_stacks_to_fd_2`); the other packages' ids identical. Blocks 155 and 160, `3056d79a` to 160's tip: crawler 3231 to 3234, 8 renamed in 155 (the ticker's "operation" thrice, the composer's wake test and its four `reading_app` tests), the lost wake's three cases added in 160; vex_checks' 136 ids identical |
| Changed assertions | 120: the amule clock contract's `time_followed(after) - before`; 130: the step-count tests compare `large.steps` and `small.steps`; 70: the contract's read without its `asyncio.sleep(0)`; 155: the composer's wake test awaits the wait, its predicate's assertion gone; none in 140; the other reports name none |
| The operator's surfaces | `git diff origin/main...HEAD -- docs ':!docs/contributing' deploy` at the closing block's tip: the dispatcher's logger name alone |

## The lot's counts

- **Fixes made to a lower block: none.** Block 30 was cut below block 35's commit before either was pushed
  (`git reflog show refactor/webui-thread-port`, 2026-12-11 23:16 to 2026-12-12 01:01).
- **Cascaded rebases: none.**
- **Runs re-triggered: none**, one run per branch, 18 runs for 18 pull requests before Wrap's two, whose first runs
  start at their opening.
- **No body called unreadable** so far: the operator has not read the stack yet.

## Pitfalls learned

- **Serena's index does not see the files created in the session** (10, 20, 35, 40), and goes stale after edits made
  outside it (50, 60): `find_implementations` gives `[]` on a new port. Its `find_referencing_symbols` missed a
  construction (10); its first `rename_symbol` right after an outside edit renamed the definition alone, a
  `find_symbol` on the file refreshing it (20). `git grep -w` caught each.
- **Serena's renames in block 155**: on a test module's private class, `rename_symbol` reported "1 changes
  applied" and renamed nothing; from `CopyConnector.read_only`, it renamed the base and the connector's override, none
  of the tests' calls (two modules). `git grep -w` caught both.
- **`sys.settrace` in a test replaces coverage's tracer** (`CTracer`, coverage 7.17 on Python 3.13, no
  `COVERAGE_CORE`): a local `LINE` event of `sys.monitoring` on one code object leaves it alone (160).
- **A grep skipping the lines holding `free_bytes=free_bytes` missed a call site** (60); the test run caught it.
- **`uvicorn.Config` configures logging at its construction** (35), so no `UvicornServerThread` is built before
  `serving_webui` is entered. **`is_alive()` right after a failed bind races the thread's end** (35): the test joins
  the webui threads first.
- **A return annotation naming a class defined lower in the module fails at import under Python 3.13** (80), `F821`
  from ruff first.
- **`getattr` is refused in the tests too** (`no-dynamic-attribute`, 90).
- **Removing an import leaves an unused dependency in `tach.toml`**, which `tach check` refuses (100).
- **mypy refuses one variable typed differently in two arms of a `match`** (120); ruff's `PLR0917` makes each `match`
  helper's argument keyword-only (120, 130).
- **A mutation that only defeats the index on `observed_at_micros < :before` survives** (130): SQLite's min/max
  optimisation still reads one row from the end.
- **`uv run poe fix` exits non-zero on its first run** when `ruff check --fix` meets an `E501` the format after it
  fixes (70); the second run is clean.
- **In zsh, an unquoted `$FILES` holding a newline-separated list is not split** (75).
- **`ast-grep test` ignores a rule's `files:` and `ignores:`** (150): a scan of a copy alone proves the scope.
- **A closing block whose review findings spread across the tree passes the file bound** (155, 160): the operator's
  three choices alone took 17 files, and the cut took a 20th block.

## Not validated

- **The Docker integration suites** ran locally in block 140 alone (`compose_integration`, 21 passed under Docker
  Desktop); continuous integration runs them on each pull request, block 155's change to the webui thread included.
- **A wake written from another thread while the virtual loop runs** (75): the tests' wakes all come from the loop's
  thread.
- **Go to definition in an IDE** (90, 100, 110 to 140).
- **A node running the lot**: the deployed node stays stopped until v5.

## `BACKLOG.md`

Block 150 wrote, with the operator's agreement (2026-12-10), that "A generic way to write the tests' stubs and spies"
takes the fakes' callback hooks. The closing block deleted the shipped Debt entry, "A callback typed by a Protocol only
where the other side is not our code". No finding of the holistic review took the backlog's exit. The adjacent items
stay open as section 6 says; lot 7's guide already holds the dispatcher's new name (block 20).

## Friction

- **Blocks past their estimate by more than its 15 %**: in lines, 10 (613 against 400), 80 (478 against 360), 90 (264
  against 170), 120 (262 against 145), 130 (241 against 200), 140 (341 against 205), 155 and 160 together (297
  against 120); in files, 50 (14 against 10), 60 (13 against 10), 100 (10 against 8), 70 (21 against 16, corrected
  before the block), 155 and 160 together (36 against 19). The helpers' blocks grow as each lambda becomes a class of a
  few lines; the closing block's estimate was the previous lot's, before its review had found anything.
- **Two waivers asked mid-lot for moves git does not pair** (10, 35, the latter after a split): each move counted
  twice.
- **Serena's stale index** cost every block that created a file its "find implementations" check.

## Next step

155's and 160's first runs are green (`49158790729`, `49158798706`), and "find implementations" holds (above). The
lead rebases the stack onto `main` if it moved, and the operator reads the stack, #944 to the closing block's pull request, and merges it
with `gh stack merge --rebase`. A release is the operator's decision, v5 planned after lots 5 to 7.
