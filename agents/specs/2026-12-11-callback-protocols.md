# A callback typed by a Protocol only where the other side is not our code

Tier Spec, settled with the operator in its Discuss on 2026-12-10 and 2026-12-11. It ships the backlog's "A callback
typed by a Protocol only where the other side is not our code" (Debt), entered by section 6 of
`agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`. The facts are measured at `d050a7f0` (appendix C).

## 1. In short

31 callbacks of `src` are typed by a `Protocol`, and 28 helpers of the tests outside their fakes. Where the function
passed is our own code, go to definition stops on the `Protocol`'s `...`, and "find implementations" finds nothing: a
reader must go and read the composition to learn what runs. This lot keeps a callback `Protocol` only where the other
side is not our code (`subprocess.run`, `os.chown`, SQLite calling us), 13 in `src`, all in adapters. Our code is
reached through its class, a behaviour that varies through an abstract class and its implementations, the rest
through a `with` block or a `match`. A gate rule refuses a callback `Protocol` outside an adapter.

## 2. What the operator will see

The logger name of some log lines, which the format prints: every event's line, its dispatcher leaving
`p2pwatch.application.steps` for `p2pwatch.adapters.driven.observability`, and the webui thread's three lines, its
module leaving `p2pwatch.adapters.driving.webui` for `p2pwatch.adapters.driven.uvicorn_webui`. No release has shipped
these names. Every subcommand, page, log line's text, notification, alert and metric is unchanged.

## 3. Decisions

- **D1. A callback whose other side is our code is replaced: by the class it calls, by an abstract class when the
  behaviour varies or when the caller may not import the class, by a `with` block or a `match` otherwise.** *Go to
  definition then reaches the code, or "find implementations" lists it, which a `Protocol` never gives.* Blocks 10 to
  140.
- **D2. A call into code its caller may not import goes through an abstract class the caller's side owns, which the
  other side implements, a driven port when the caller is the core; a state two adapters share goes through the
  core.** *Martin's dependency inversion and Cockburn's driven port, a driving adapter staying on its use cases (D6 of
  the hexagonal spec); the four such calls (the webui's thread, its app, the copier's reader, the shutdown during an
  opening) become nominal, so the IDE lists who implements them.* Blocks 30, 70, 80 (Corrected: 30, 35, 70, 80).
- **D3. Dispatching an event is a driven port, `EventDispatcher`, and the dispatcher an adapter on three ports.**
  *An event is the core's output to the operator (log, metric, notification), so a step's test doubles it at that
  edge, reading typed events, as Khorikov's domain logger does; the tests' assertions on events stay as they are.*
  Blocks 10, 20.
- **D4. The SQLite connector stays the one object building connections, and each kind of connection is a subclass of
  `ConnectionScope` holding its opening.** *The opening becomes a method of a class, not a function handed to a
  generic one (the GoF's Template Method); the connector, which lives for the process, keeps the pieces every opening
  needs.* Block 80.
- **D5. The composition builds `StdlibLogger` by its class, and its tests read the lines with pytest's `caplog`.**
  *Nothing is doubled: the test reads what the operator reads, and no abstraction is added for the tests alone.*
  Block 100.
- **D6. The tests' helpers follow D1, but the fakes' hooks (13 once block 70 has removed one), which go with the
  backlog's "A generic way to write the tests' stubs and spies".** *That lot chooses how a test scripts a double, and
  replaces the hooks anyway.* Blocks 110 to 140.
- **D7. A gate rule refuses a callback `Protocol` in `src` outside `adapters/`.** *Only an adapter receives a function
  that is not ours (`subprocess.run`, `os.chown`, `apprise.Apprise`, ...), so the core and the composition need none.*
  Block 150.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks that hold them: appendix B.

### Following the program

- **A reader follows a step's event.** "Find implementations" from `EventDispatcher.dispatch` lists the observability
  dispatcher and the tests' spy. *Today: `EventDispatch` lists nothing.*
- **A reader follows the webui's relaunch from its watch.** It lists the uvicorn webui thread and its fake. *Today:
  `WebuiRelaunch` lists nothing.*
- **A reader follows a connection's opening from the scope's entry.** It lists the four kinds of connection scope.
  *Today: `Opening` lists nothing.*
- **A reader follows a migration's progress line, a database's shutdown check, the copier's reader, the webui's app.**
  Each lists its implementations, the shutdown check reaching the store the shutdown's use case writes. *Today:
  `Tick`, `ShutdownCheck`, `ReaderConnector`, `AppScope` list nothing.*
- **A reader follows the composition's loggers, the matcher's attributes, the config's reads, the command line's
  paths.** Go to definition reaches the code. *Today: `LoggerFactory`, `AttributeExtractor`, `FileRead`,
  `CwdResolver` stop on a `Protocol`.*

### A new callback

- **A callback `Protocol` is written in `src` outside an adapter.** The gate fails, naming its rule. *Today: it
  passes.*
- **One is written in an adapter.** The gate passes it: whether its other side is ours is the review's (section 6).

### What must not change

- Every behaviour the tests check: the tests each package collects, but those appendix A removes, moves or renames,
  each named there; a changed assertion is read in its block's diff of `tests/`.
- Every surface the operator reads, but the logger names of section 2.
- The 13 callbacks whose other side is not our code, and the 4 such helpers of the tests.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/pending-notification-store` | the outbox behind a store; the spec (Corrected: past the line bound, waived) | 400 lines, 16 files (Corrected: 613 lines, 16 files) |
| 20 | `refactor/event-dispatcher-port` | the event port, the dispatcher an adapter; past the file bound | 480 lines, 44 files |
| 25 | `refactor/steps-without-await-synchronous` | (Corrected: added in Act) the steps' methods left `async` without an await made synchronous | 238 lines, 18 files (the review's recount: about 280 lines, 19 files) |
| 30 | `refactor/webui-app-scope` | (Corrected: split in Act) the webui's app scope, the server thread's package | 370 lines, 17 files with 35 (Corrected: 61 lines, 12 files) |
| 35 | `refactor/webui-thread-port` | (Corrected: split in Act) the webui thread's port, its adapter; past the line bound, waived | (Corrected: 668 lines, 15 files, its two moves unpaired by git; 363 lines and 13 files once both paired, `-M10%`) |
| 40 | `refactor/ticker-block` | the ticker's `with` block and its progress class | 240 lines, 14 files |
| 50 | `refactor/free-space-meter-directory` | the free space meter takes the directory | 130 lines, 10 files |
| 60 | `refactor/sqlite-free-space-meter` | the SQLite adapter measures through the meter | 130 lines, 10 files |
| 70 | `refactor/shutdown-request-at-once` | the shutdown request's predicate set at once, read by the connector (Corrected: past the file bound, waived) | 210 lines, 16 files (Corrected: 21 files planned, `ProcessComposer`'s dead `loop` removed) |
| 75 | `test/fake-shutdown-request-store-removed` | the tests take the shutdown request's store, its fake goes | 110 lines, 15 files |
| 80 | `refactor/connection-scope-subclasses` | a scope class per kind of connection, the copier's reader | 360 lines, 17 files |
| 90 | `refactor/matcher-config-command-line-callbacks` | the matcher's attributes, the config's reads, the command lines' paths | 170 lines, 9 files |
| 100 | `refactor/exit-timer-and-loggers` | the exit timer's beat and traceback, the composition's loggers | 220 lines, 8 files |
| 110 | `test/write-refusal-class` | the store contracts' write refusal; at the file bound | 120 lines, 20 files |
| 120 | `test/callback-helpers-other-packages` | the tests' helpers of `amule`, `coverage_checks`, `vex_checks` | 145 lines, 8 files |
| 130 | `test/callback-helpers-crawler-persistence` | the crawler's SQLite tests' helpers | 200 lines, 7 files |
| 140 | `test/callback-helpers-crawler` | the crawler's other tests' helpers | 205 lines, 10 files |
| 150 | `chore/no-protocol-outside-adapters` | the gate rule, `.claude/CLAUDE.md`, the architecture page | 80 lines, 7 files |
| 155 | `refactor/review-design-and-names` | (Corrected: added in Wrap) the holistic review's design choices and names: `ProgressLine`, `CopyConnector.interruptible_reader`, `serving_webui`, the tests' names | (Corrected: 205 lines, 19 files) |
| 160 | `docs/callback-protocols-wrap` | closing block | 120 lines, 19 files (Corrected: 92 lines, 17 files, once 155 split off) |

One stack from `main`. Block 10 comes first, so that the dispatcher, once an adapter in block 20, reaches the
notifications through a port; blocks 40 to 75 come before 80, whose scopes take the ticker's block, the meter's
directory and the shutdown request's reader; block 150 comes last in `src`, its rule failing until no callback
`Protocol` is left outside an adapter. Two blocks pass a bound, each flagged on its row for the operator's waiver
(Corrected: four, block 10 measured at 613 lines and block 35 at 668, the moves git does not pair counted twice; the
operator's waivers, 2026-12-11; and block 70 past the file bound, 2026-12-12): each is one operation, which the operator
keeps whole past the bounds (the composition's wiring lot, 2026-12-07), a departure from `agents/workflow.md`, whose
text waives a purely mechanical block alone. Block 20 replaces one callback by a port at its 11 callers and their 19
test modules; moving the dispatcher first, the estimate's one piece without a transition, would move a file the next
block renames. Block 110 replaces one helper of the tests in the 18 fixtures that return it. The estimates are a Sonnet
agent's at `d050a7f0` (`.reviews/callback-protocols-estimates.md`), about 15 % either way, its blocks numbered otherwise
(its 50a and 50b are 50 and 60, 70 is 80, and this table's rows 70 and 75 its "Block 70, third design" and "Block 75",
the virtual loop's module added to the latter, 80a and 80b are 90 and 100, 90 is 110, 100a to 100c are 120 to 140, 110
is 150); the closing block's is the previous lot's, 117 lines and 19 files. (Corrected: the closing block measured 297
lines and 36 files, past the file bound, and split in Wrap into 155 and 160; the operator accepted a 20th block, past
the lot's 19, 2026-12-13.)

## 6. Limits and scope

### Accepted limits

- **Inside an adapter, the gate does not tell our code from another's**: a callback `Protocol` over our own code
  written there passes it, and only the review finds it. A rule cannot know where the value passed comes from.
- **A `Protocol` imported under another name passes the gate** (Corrected: added in the closing block, appendix A's
  block 150): the rule reads the base as written, so only the review finds it.
- **The tests are outside the rule**: their fakes' 13 hooks keep their `Protocol` until the stubs and spies lot, and 4
  helpers type a function that asyncio, pytest-asyncio, `AsyncExitStack` or a child interpreter calls.
- **Nothing holds that a method of `application/` declared `async` awaits something** (Corrected: block 25): ruff's
  `RUF029` (`unused-async`, preview) skips methods (`uv run ruff check --preview --select RUF029 packages/*/src`
  passes with five such methods at `e20e9b03`), and an ast-grep rule cannot tell an implementation of an `async`
  abstract method (`StallWatch.run_once`) from a method that could be synchronous; appendix B runs block 25's walk at
  the last tip.
- **Behind a driven port or an abstract class, go to definition still stops on the abstract method**; "find
  implementations" lists the implementations, as for every port (section 6 of
  `agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`).
- **Inside a `with` block written with `contextlib.contextmanager`, the call to the block's body is the standard
  library's**: the body reads in place, where its caller wrote it.

### Decisions replaced

- `.claude/CLAUDE.md`'s hard rule "A test never patches a module (...): what it tunes is a parameter, a port or a
  callback `Protocol`": a test tunes a parameter or a port; a callback `Protocol` only types what is not our code (D1).
- Block 87 of `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, the first signal "schedules the run state's
  change on the loop", and A3 of `agents/specs/2026-10-25-fake-contract-tests.md`, "a write to the run state is read
  after one `await asyncio.sleep(0)`": the predicate is set in the call, the wait alone following on the loop (block
  70).
- In `agents/specs/2026-12-07-composition-composers-and-connection-scopes.md`, D4's "each opening returns a scope":
  each kind of opening is a scope's class (D4), and `ReaderConnector` goes.
- In `.claude/rules/persistence.md`, "`SqliteDatabaseConnector` opens every connection": its scopes do, in its module
  (D4).
- The glossary's `composer` row, "the process's makes every adapter a test replaces": unchanged, `StdlibLogger` being
  replaced by no composer's test (D5).
- In `agents/specs/2026-12-07-composition-composers-and-connection-scopes.md`, "Names": "`LoggerFactory` and
  `AppScope`, callback Protocols": `LoggerFactory` goes and `AppScope` is an abstract class (D1, D5).

### Adjacent backlog items

- **A generic way to write the tests' stubs and spies**: gains the fakes' 13 hooks (D6), its line saying so, written by
  block 150 with the operator's agreement (2026-12-10).
- **Lot 5, the webui**: its new code follows D1; the webui's thread moves in block 30, the app untouched.
- **Lot 7, the migration guide and the docs**: the guide's list of logger names gains the dispatcher's new name
  (section 2), written by block 20.
- **Contract tests for the fakes of outside systems**: untouched; the 13 callbacks that stay are typed against what
  `subprocess`, `os`, `grp`, `pwd`, `faulthandler`, `ctypes`, `sqlite3`, apprise and httpx accept or call.
- **Test quality**, **no wait left unarmed in a session**, **lot 6**, **the Grype scan back on p2pwatch**, **multi
  network**, **sort the files view by first seen**, **the webui in the visitor's time zone**, **`merge` refuses a
  source whose schema is not the node's**, **mutation testing in the gate**, **adopt ty**, **drop the wxWidgets
  build**: untouched, none types a callback.

## Appendix A. Design, block by block

The 31 callbacks of `src` and their exits (appendix C, C1): 13 stay, the other side not ours: `CommandRunner` (three),
`AccountFinder`, `OwnerChanger` (two), `Linker`, `DumpTracebackLater`, `CancelDumpTracebackLater`, `_MallocTrim`,
`AppriseFactory`, `TransportFactory`, `SqlFunction`. 18 go, each in the block below that names it.

### Block 10, the pending notifications behind a store (D3)

- `NotificationOutbox` (`application/steps/notification_outbox.py`) becomes a Writer/Reader pair and one store, since
  the dispatcher, an adapter from block 20, may import no step, and the sender, a step, keeps reading it:
  - `PendingNotificationWriter` (`application/ports/driven/pending_notification_writer.py`):
    `record_pending(notification, *, destinations)`, today's `leave`, one entry per destination, none for none; and
    `set_send_ended(entry)`, today's `remove`, called once a send has ended, the reader no longer returning it.
  - `PendingNotificationReader`: `read_oldest(destination) -> PendingNotification | None`, today's `oldest`, and
    `wait_until_pending(destination)`, today's `wait_for_an_entry`.
  - `AsyncioPendingNotificationStore` (`adapters/driven/asyncio_pending_notification_store.py`), implementing both,
    named as `AsyncioShutdownRequestStore`. A store in memory has no fake.
- **The store waits on its own `asyncio.Event` per destination and leaves the `Waker`**: `record_pending` sets the
  destination's event; `wait_until_pending` clears and awaits it while `read_oldest` gives `None`. `WakeSubject` loses
  `NOTIFICATION`. The dispatcher runs on the crawler's loop alone, so no `call_soon_threadsafe`.
- `NotificationLeaver` goes: `ObservabilityDispatcher` (still a step here) takes
  `pending_notification_writer: PendingNotificationWriter`.
- `NotificationSender` takes `pending_notification_reader` and `pending_notification_writer`, the composition giving
  the store for both.
- `CrawlComposer.outbox` becomes `pending_notification_store`.
- `tach.toml`: the two ports, the store; `p2pwatch.application.steps` and `p2pwatch.composition` follow their imports.
- `docs/contributing/architecture.md`, section 10: the outbox's sentences and its mermaid node.
- **Tests**: `tests/application/steps/test_notification_outbox.py`'s 7 tests become
  `PendingNotificationStoreContract` (`tests/contracts/application/ports/driven/pending_notification_store_contract.py`),
  run by `tests/adapters/driven/test_asyncio_pending_notification_store.py`; its test reading
  `WakeSubject.NOTIFICATION` goes with the wake. `test_notification_sender.py`, `test_observability_dispatcher.py`
  (its `_Left` spy goes, a test reading `read_oldest` per destination) and `test_crawler_lifecycle.py` build the store.
- **Why**: D3 needs the notifications reached through a port; the names follow the stored domain type,
  `PendingNotification`, as every store does (`DecisionWriter`), and the verbs pass `writer-verbs.yml` and
  `reader-verbs.yml` (`set_` as `TrackedDownloadWriter.set_completed`). The `Waker` couples a write to a database with
  a wake; in a store in memory the data and its wait are one object, as in `AsyncioShutdownRequestStore`.

### Block 20, the event port (D3)

- `EventDispatcher` (`application/ports/driven/event_dispatcher.py`): one abstract method,
  `dispatch(event: Event) -> None`, **synchronous**, its docstring the promise "the event's log line, node metrics
  and notification are left before it returns".
- `EventDispatch` goes. `CrawlerLifecycle` and the 10 steps that dispatch (`catalog_reevaluator`, `cataloguer`,
  `download_decider`, `download_starter`, `download_tracker`, `file_evaluator`, `node_health`, `search_worker`,
  `source_watcher`, `status_watcher`) take `event_dispatcher: EventDispatcher` and call
  `self._event_dispatcher.dispatch(event)`, the 16 `await`s going.
- `ObservabilityDispatcher` leaves `application/steps/` for
  `adapters/driven/observability/observability_event_dispatcher.py`, `ObservabilityEventDispatcher(EventDispatcher)`,
  built on `Logger`, `NodeMetricWriter`, `PendingNotificationWriter` and the destinations, its body unchanged: an
  adapter on three ports and the domain's `plan_observability`.
- `CrawlComposer.dispatch` becomes `event_dispatcher`, returning the adapter; its 11 keyword sites follow.
- `tach.toml`: the port; `p2pwatch.adapters.driven.observability` gains the four ports; the steps and the composition
  follow their imports.
- `docs/migration-4x.md`: the dispatcher's logger name (section 2). `docs/contributing/architecture.md`, section 10:
  the mermaid's `dispatch(Event)`, the paragraph on the steps receiving `dispatch` "comme un rappel" (a calque the
  operator refuses), the map's row.
- **Tests**: `tests/fakes/application/steps/fake_event_dispatch.py` becomes
  `tests/fakes/adapters/driven/fake_event_dispatcher.py`, `FakeEventDispatcher(EventDispatcher)`, a spy keeping
  `events`, `events_of`, `watch_for_a_suspension` and `suspended_before_each_event`; `tests/fakes/application/steps/`
  goes. The 19 test modules passing a dispatch take `event_dispatcher=`, their assertions unchanged.
  `test_supervisor.py`'s `_DispatchRaising` and `_DispatchRaisingAtTheEnd` become one stub of the port,
  `FakeRefusingEventDispatcher(refused=..., refused_kind=...)` (`tests/fakes/adapters/driven/fake_refusing_event_dispatcher.py`),
  raising `refused` at each event of `refused_kind`, every event by default: a port's implementation lives in the
  fakes (`test_no_class_under_tests_outside_its_fakes_implements_a_port`), under a public name
  (`test_each_fakes_file_holds_one_double_named_after_it`).
  `test_observability_dispatcher.py` (12 tests) moves to
  `tests/adapters/driven/observability/test_observability_event_dispatcher.py`, calling `dispatch` without `await`.
  No contract: the port has nothing to read back (D1 of `agents/specs/2026-10-25-fake-contract-tests.md`), as
  `Logger` has none.
- **Why synchronous**: today's body awaits nothing, and the steps rely on it (an iteration cut after a write has left
  its event); a synchronous method makes it hold by its type. **Why the name**: the port keeps the code's word,
  `dispatch`; the adapter has no system of its own to replace, its outputs being three ports, so it takes the
  concern they serve, then the port's thing and role (the operator's review of the names, 2026-12-11).
- **Past the file bound**: section 5.

### Block 25, the steps' methods without an await (Corrected: added in Act, block 20's adjacent defect)

(Corrected: the operator's agreement, 2026-12-11, block 20's teammate having found it.)

- Once the dispatch is synchronous (block 20), five methods of the steps stay `async` without awaiting anything, their
  only `await` having been the dispatch: `NodeHealth.open_alert` and `NodeHealth.end_alert`, `FileEvaluator.evaluate`,
  `DownloadTracker._record_completion`, `SourceWatcher._alert_sources`. Each becomes synchronous, and its callers lose
  their `await`; a method that thereby loses its last `await` follows, until no method of `application/` is `async`
  without awaiting, but an abstract method's declaration, an `__aenter__` or `__aexit__`, which `async with` requires,
  an implementation of an `async` abstract method, which its interface requires (`StallWatch.run_once`, `Job`'s), and
  `WebuiRelaunch.__call__`, a `Protocol`'s stub, until block 35 (Corrected: 35, after the split). At `e20e9b03` the
  cascade adds nine: `NodeHealth.record`, `Cataloguer.catalog`, `DownloadTracker._handle_completions`,
  `DownloadTracker.track`, `Supervisor._alert_on_bugs`, `SearchWorker._record_observations`,
  `KeywordSearch._record_searches_failed`, `DownloadDecider.queue_new_candidates`, `StatusWatcher._read_channel`
  (`.reviews/callback-protocols-estimate-25.md`, done on a scratch copy, the crawler's tests passing with coverage off;
  the gate runs in Verify).
- **Tests**: their calls lose the `await`; a test left with nothing to await becomes synchronous (43 at `e20e9b03`, in
  `test_node_health.py`, `test_file_evaluator.py`, `test_cataloguer.py` and `test_describe_node_service.py`). A
  `test_nothing_is_awaited_*` whose write and event now sit in synchronous code is held by the type and goes:
  `test_node_health.py`'s `test_nothing_is_awaited_between_a_rule_turning_failing_and_its_alert`,
  `test_file_evaluator.py`'s `test_nothing_is_awaited_between_a_decision_s_write_and_its_notification` and
  `test_download_tracker.py`'s `test_nothing_is_awaited_between_a_completion_s_write_and_its_notification`.
  `test_source_watcher.py`'s `test_nothing_is_awaited_between_a_source_s_observations_and_its_alert` stays, its write
  in an `async` method, and so does `FakeEventDispatcher.watch_for_a_suspension`, which it uses.
- **Why**: as block 20's dispatch, a method that cannot suspend says so by its type, so a caller's "nothing suspends
  between a write and its event" holds by the type; an `async` method that awaits nothing makes its caller's `await`
  read as a point where the iteration could be cut.
- **Check**: an AST walk of `packages/*/src` listing the `async` functions whose own body awaits nothing (no `await`,
  `async for`, `async with`, `yield`), skipping a method decorated `@abstractmethod`, prints under `application/` 8
  lines at `e20e9b03` (the five methods, `LastResortAtRunEnd.__aenter__` and `__aexit__`, `WebuiRelaunch.__call__`), 4
  at block 25's tip (`StallWatch.run_once` joining the three that stay) and 3 at block 35's (Corrected: 35, after the
  split; 4 at block 30's). Nothing holds it after the lot: section 6.

### Blocks 30 and 35, the webui's thread (D2)

- (Corrected: **the cut**, made in Act with the operator's agreement, 2026-12-11, the block measuring 710 lines and 21
  files (`de8ab9eb`, the unsplit commit), two of its moves unpaired by git: block 30 the app scope, an abstract class
  `ProcessComposer` implements, and `UvicornServerThread` with its tests moved to `adapters/driven/uvicorn_webui/`, the
  composition still serving through `ServedWebui`; block 35 the port, `UvicornWebuiThread`, the watch, the composers and
  `test_served_webui.py`'s move. Two operations, two of D2's calls, the webui's app and its thread, with no transition
  between them.)
- `WebuiThread` (`application/ports/driven/webui_thread.py`): `is_alive() -> bool` and `async relaunch() -> None`,
  replacing `WebuiThreadAlive` and `WebuiRelaunch`. `WebuiThreadWatch` and `CrawlComposer` take
  `webui_thread: WebuiThread`.
- `ServedWebui` (`composition/served_webui.py`) becomes `UvicornWebuiThread(WebuiThread)`, and `UvicornServerThread`
  moves beside it, unchanged, in one package, `adapters/driven/uvicorn_webui/` (`uvicorn_webui_thread.py`,
  `uvicorn_server_thread.py`), one tach module as `observability` and `persistence_sqlite` are: a driven port is
  implemented by an adapter (the glossary's `driven` row), and two sibling modules of `adapters/driven/` would be two
  adapters, one importing the other.
- `WebuiThreadBuilder` goes: `UvicornWebuiThread(app_scope, *, address, start_timeout_seconds, join_timeout_seconds)`
  builds each thread by `UvicornServerThread`'s class.
- `serve_webui` goes: `UvicornWebuiThread` is an async context manager, serving on a thread built anew at its entry,
  stopping the latest at its exit; `CrawlerComposition.run` enters `composer.webui_thread()`. (Corrected: in the
  closing block, the holistic review finding an instance whose two methods raise before its entry, the operator's
  choice, 2026-12-13: `UvicornWebuiThread(first, *, app_scope, address, start_timeout_seconds, join_timeout_seconds)`
  is built on its first thread, started, and `serving_webui(app_scope, *, address, start_timeout_seconds,
  join_timeout_seconds)`, an async context manager function of its module, starts that thread, yields the instance
  and stops the latest at its exit, as `serve_webui` did with `ServedWebui`; `ProcessComposer.webui_thread()`
  returns it, and the moved tests enter `serving_webui(FakeAppScope(...), ...)`.)
- `AppScope` becomes an abstract class of the adapter's module, `open_app() -> AbstractContextManager[Starlette]`,
  which `UvicornServerThread` enters on its own thread. `ProcessComposer` implements it: its `reading_app` becomes
  `open_app`, and `webui_thread()` passes `self` (the operator's choice, 2026-12-11: no class added, the composer
  already builds that app).
- `WEBUI_START_TIMEOUT_SECONDS` and `WEBUI_JOIN_TIMEOUT_SECONDS` move to `composition/crawl_composer.py`, which sums
  them into the watch's time limit; `process_composer.py` imports them from there.
- `tach.toml`: the port, the package `p2pwatch.adapters.driven.uvicorn_webui`; `p2pwatch.adapters.driving.webui` loses
  the thread's module.
- `docs/contributing/architecture.md`: section 10's "La webui n'est pas reconstruite", section 12's rows.
- **Tests**: `test_webui_thread_watch.py`'s `_Webui` becomes `FakeWebuiThread(WebuiThread)`
  (`tests/fakes/adapters/driven/fake_webui_thread.py`), a stub, no contract;
  `tests/support/composition/crawl_composer.py` passes it, `never_relaunched` goes.
  `tests/composition/test_served_webui.py` (8 tests) and `tests/adapters/driving/webui/test_uvicorn_server_thread.py`
  (11) move to `tests/adapters/driven/uvicorn_webui/`, the first as `test_uvicorn_webui_thread.py`, after its module,
  entering `UvicornWebuiThread(FakeAppScope(...), ...)`; `FakeAppScope` implements `AppScope` (`open_app`) and records
  its entries and exits. `test_process_composer.py`'s `reading_app` tests call `open_app()`.
- **Why two classes**: `UvicornServerThread` stays a one-shot thread, `UvicornWebuiThread` the one that relaunches;
  each keeps one job, and go to definition from `relaunch` reaches both. **Why the app's connections open on the
  webui's thread**: handing it connections opened elsewhere needs `check_same_thread=False`, after which nothing stops
  the first thread using them (C5).

### Block 40, the ticker's block (D1)

- `application/ports/driven/ticker.py`: `Operation` and `Tick` go; `Ticker.run(operation, *, tick, period)` becomes
  `Ticker.ticking(progress, *, period) -> AbstractContextManager[None]`, "calls `progress.report` a period or more
  after the previous call, with the time since the block began, while the block runs; never once it has exited".
- `Progress(ABC)`, `report(self, *, elapsed: timedelta) -> None`, the ticker's interface to its caller's progress
  line, in its own module, `application/ports/driven/progress.py` (Corrected: not beside `Ticker`, since
  `tests/test_port_files.py` holds one abstract class per file of `application/ports/`, named after it; a `tach.toml`
  entry, which the ticker's port, `threading_ticker` and `persistence_sqlite` depend on); the gate reads every class of
  `application/ports/` as a port, so its doubles sit in the fakes. (Corrected: in the closing block, the holistic
  review finding a bare `Progress` read as an amount beside `ActivityProgress`, the operator's choice, 2026-12-13:
  `ProgressLine`, in `progress_line.py`, its spy `FakeProgressLine`, `ticking`'s parameter `progress_line` and the
  SQLite adapter's four classes `_<Kind>ProgressLine` following.)
- `ThreadingTicker.ticking`: a `contextmanager` starting its thread at the entry, ending and joining it in its
  `finally`.
- The SQLite adapter's `_MigrationsProgress`, `_ReclaimProgress`, `_CopyProgress` and `_ComparisonProgress` subclass
  `Progress`, their `__call__` renamed `report`; the four `ticker.run(lambda: ...)` become
  `with ticker.ticking(...):` around the statement.
- **Tests**: `ticker_contract.py` writes its operations in the block; its `_Ticks` and `test_threading_ticker.py`'s
  `_TickRecordingItsThread` become one spy, `FakeProgress` (`tests/fakes/adapters/driven/fake_progress.py`), keeping
  each report's elapsed time and thread; no contract, a spy. `test_run_returns_what_its_operation_returns` goes, a
  block returning nothing (Corrected: and the contract's three other tests naming `run` take the block's wording:
  `test_run_raises_what_its_operation_raises`, `test_no_tick_comes_once_run_has_returned`,
  `test_run_returns_without_waiting_for_its_period`). `test_threading_ticker.py`,
  `FakeTicker` and `FakeShutdownRequestingTicker` follow (the latter's `ShutdownRequest` hook stays, D6).
- **Why**: the operation is our code, which a block runs in place; the progress line varies by caller, four
  implementations, so an abstract class. Precedent: `LoopWatchdog.exit_if_the_loop_freezes`.

### Blocks 50 and 60, the free space meter's directory (D1)

- **The cut**: block 50 the port, `ShutilFreeSpaceMeter`, the decider, the crawl composer, the contract and the two
  meter's fakes, the SQLite adapter's lambdas becoming `lambda path: ShutilFreeSpaceMeter().free_bytes(path)`;
  block 60 `FreeBytesMeter` in the copier and the connector, their tests, the support module and `FakeFreeBytes`.
- `FreeSpaceMeter.free_bytes(self) -> int` becomes `free_bytes(self, directory: PurePath) -> int`;
  `ShutilFreeSpaceMeter()` takes nothing. `DownloadDecider` takes `output_directory: PurePath`, which the crawl
  composer gives.
- `FreeBytesMeter` goes: `SqlitePreMigrationCopier` and `SqliteDatabaseConnector` take
  `free_space_meter: FreeSpaceMeter` and measure `path.parent`; the four lambdas of `process_composer.py` and `main.py`
  become one `ShutilFreeSpaceMeter()` each.
- `tach.toml`: `p2pwatch.adapters.driven.persistence_sqlite` gains the port.
- **Tests**: the port's contract takes abstract fixtures `directory` and `inaccessible_directory`;
  `tests/fakes/adapters/driven/fake_free_bytes.py` goes, merged into `FakeFreeSpaceMeter`, which keeps the directories
  it is asked about; `FakeBrokenFreeSpaceMeter` follows; the decider's builder in
  `tests/support/application/steps/download_cycle.py` gives the directory, and one test asserts the meter was asked
  about it.
- **Why**: the SQLite adapter measures the directory of each database it opens, which no meter built on one directory
  answers, and it may not build `ShutilFreeSpaceMeter` itself. `PurePath`: the core reaches `pathlib` by `PurePath`
  only.

### Block 70, the shutdown request seen at once (D2)

- `AsyncioShutdownRequestStore` takes no loop: `set_shutdown_requested()` sets a plain attribute at once, safe from a
  signal's handler and from any thread, then, when a wait has begun, schedules its event's set on that wait's loop;
  `is_shutdown_requested()` reads the attribute; `wait_until_shutdown_requested()` keeps its running loop, then
  returns at once if the attribute is set, else awaits the event. Each side writes its own attribute before reading
  the other's, so no wake is lost, and no lock is taken, which a signal's handler could wait on in its own thread.
  `ShutdownRequestReader`'s docstrings say so: the predicate true from the request's call, on any thread; the wait on
  the crawler's loop, returning once the request reaches it. The module's docstring follows.
- `ShutdownCheck` goes: the connector takes `shutdown_request_reader: ShutdownRequestReader` and hands
  `set_progress_handler` its bound `is_shutdown_requested` (SQLite calls us); `ProcessComposer` builds the store without
  its loop and gives it to the connector. (Corrected: `ProcessComposer` loses its `loop` parameter, which nothing reads
  once the store takes none, `crawler_composition.py` and `test_process_composer.py` following; an adjacent defect fixed
  in the block past the file bound, the operator's waiver, 2026-12-12.) `PosixProcess.is_signalled`, read by nothing
  once the connector reads the store, goes; its count stays, for the second signal's exit. `RequestShutdownService` is
  unchanged: the process's handler already calls it.
- `main`'s merge gives its connector an `AsyncioShutdownRequestStore()` that nothing writes nor waits on, for
  `lambda: False`: the merge keeps Python's own Ctrl-C.
- `tach.toml`: the SQLite adapter gains the reader's port; `p2pwatch.adapters.driving.process` keeps its one
  dependency, the use case.
- `docs/contributing/architecture.md`, "Un signal est traité à sa réception": the request's predicate is set in the
  handler itself, its wait following at the loop's next turn.
- **Tests**: `ShutdownRequestStoreContract` gains the predicate true at once after the request, and its two waits
  lose the `asyncio.sleep(0)` the new promise makes needless; `test_asyncio_shutdown_request_store.py` adds a request
  made from another thread waking the wait, and loses
  `test_a_change_is_deferred_to_the_loop_thread_via_call_soon_threadsafe`, which asserts the opposite, with
  `FakeRecordingEventLoop`, which no other test uses, and its hook `LoopCallback`. It,
  `test_asyncio_shutdown_deadline.py` and `test_crawler_composition_shutdown_bound.py` build the store without a loop.
  The support module's `ShutdownFlag` (7 constructions, in `test_sqlite_database_connector.py`) and `_never_requested`
  (6 sites in that module) become the store, set or not, which the synchronous builders reach without a loop (149 test
  functions in 45 files); `test_sqlite_pre_migration_copier.py` likewise. `test_posix_process.py` loses its reads of
  `is_signalled`, its request still read from the use case's fake.
- **Why through the core**: the connector and the process are two adapters, which import each other no more than
  they may implement each other's ports (D6 of `agents/specs/2026-10-18-hexagonal-architecture.md`: a driving
  adapter on driving ports only), so the state they share goes through the use case the process already calls.
  **Why the existing store**: one fact, one store; its predicate set at once only lets the supervisor and the
  reevaluation, its readers, stop a turn sooner, the wait staying on the loop. **Why no loop at its construction**:
  only a wait needs one, so the merge, which never waits, builds the store itself, where a loop opened for nothing
  or a reader answering no outside the store's contract would fake it (the operator's choices, 2026-12-11). A
  request from the webui reaches the predicate too, to no effect: the databases are opened before the webui starts
  (`CrawlerComposition.run`).

### Block 75, the shutdown request's fake removed (adjacent defect)

- `tests/fakes/adapters/driven/fake_shutdown_request_store.py` and its test go: the 12 test files that build it (17
  constructions, `grep -rn 'FakeShutdownRequestStore()' packages/crawler/tests`, less the fake's own test) build
  `AsyncioShutdownRequestStore()`.
- `tests/support/virtual_time.py`: the store wakes a wait through `call_soon_threadsafe`, which writes to the loop's
  own wake-up socket, and `_VirtualSelector.select` asserts that no I/O is ready, which 7 of those files, marked
  `virtual_time`, then fail. `VirtualLoop` marks the keys its loop registered at its construction (the selector's
  `get_map()`, a public API) as the loop's own; `select` returns those when they alone are ready, the virtual time
  unchanged, so the loop drains its wake as a real one does, and still refuses any other ready I/O. Probed by the
  spec's review: the 12 files pass once the virtual loop accepts the wake, no test needing an added turn.
- **Why**: a store in memory has no fake (`.claude/CLAUDE.md`); the fake stood for a store that needed a loop at its
  construction, which block 70 removes. Found in the Discuss, the operator's agreement (2026-12-11).

### Block 80, a scope class per kind of connection (D4)

- `ConnectionScope` becomes abstract: `__enter__` calls its abstract `_open()`, `__exit__` closes, `__del__` warns
  when never entered, as today; each subclass names its opening for the warning.
- Four subclasses in the connector's module, which alone opens connections (`no-sqlite-connect`):
  - `MigratedReadWriteConnectionScope`: a database read-write, brought to the current schema at its entry (the
    pre-migration copy, the migrations, the reopen, the memory's release); the connector's `_open_database`, `_open`,
    `_connect` and `_stop_if_requested` move into it, with the pieces it receives.
  - `ReadOnlyConnectionScope`: read-only, `query_only`, its rows by name, `fold_for_search`.
  - `InterruptibleReadOnlyConnectionScope`: the same, a requested shutdown interrupting its statements.
  - `InMemoryConnectionScope`: an empty database in memory, to attach those a check reads.
- The connector keeps `catalog`, `local`, `database`, `reader`, `in_memory` and `catalog_version`, each returning its
  scope built with the pieces it holds. `Opening` goes.
- `ReaderConnector` and `reader_connector.py` go:
  - `SqliteSqlExecutor` takes `connector: SqliteDatabaseConnector`; `ReadingComposer` passes it.
  - The copier may not import the connector, which imports it: `CopyConnector(ABC)` in the copier's module,
    `read_only(path) -> AbstractContextManager[sqlite3.Connection]` (an interruptible read-only connection on a
    copy), implemented by the connector, which passes itself to `ensure_copy`. (Corrected: `interruptible_reader(path)`,
    in the closing block, the holistic review finding the connector's `read_only` returning the interruptible scope
    beside `reader`'s plain one, the operator's choice, 2026-12-13.)
- **Adjacent defect, fixed here**: `_rename_without_replacing(..., link: Linker = os.link)` takes a value two tests
  tune from a parameter's default, where a value a test tunes comes from the composition, and the tests reach it by
  importing the private function; `SqlitePreMigrationCopier` receives `link: Linker` from the composition
  (`os.link`), and its tests pass theirs to the copier.
- `.claude/rules/persistence.md`: the connector opens every connection through its scopes.
- **Tests**: the connector's and the executor's tests build the scopes through the connector, as today; the copier's
  tests pass `database_connector()` as its `CopyConnector` and `link=os.link`. (Corrected: the scopes' tests and the
  copier's go through the real connector, no test subclass of `ConnectionScope` or `CopyConnector`, the operator's
  choice, 2026-12-12: a scope never entered is seen by its file still absent, the copier's interruption by the real
  connector on a shutdown requested over a copy past 1000 instructions, and
  `test_the_latest_copy_is_read_through_the_reader_connector_given` goes, which that test now holds.)
- **Why**: the operator's choice (2026-12-11), each opening a method of its class; the names say the kind of
  connection, `ReadOnly` rather than `Reader`, which names our ports.

### Blocks 90 and 100, the remaining callbacks of `src` (D1, D5)

- **The cut**: block 90 the matcher's attributes, the config's reads and the two command lines; block 100 the exit
  timer's beat and traceback, and the composition's loggers. Each item is independent of the others.
- `AttributeExtractor` and `READERS_BY_ATTR` (`domain/matching/matchers.py`) go: `NumericAttribute`, a
  `type NumericAttribute = Literal[...]` of the three names in `domain/matching/config.py`, written as `Scope` is,
  which the schema already reads, types the definition's `attr`, and the matcher reads
  the candidate's attribute by a `match`. The schema's `attr_between` takes `NumericAttribute`, its own list and its
  comment going. The constructor's `ValueError` on an unknown name goes, the type closing the set.
- `FileRead`, `_read_into` and `_parsed` (`adapters/driven/config/crawler_config.py`, `filesystem_config_checker.py`)
  go: `problems_kept_in(problems)`, a `contextmanager` keeping an `InvalidConfigError` of its block in `problems`, and
  `_refused_with(problems, *, superseded_keys)`, raising them at its end; each read parses in such a block.
- `CwdResolver` goes in the crawler's and `vex_checks`' command lines: `_add_config_options`, `_add_merge_options` and
  `_add_image_options` become methods passing `type=self._under_cwd`; argparse's `type=` is typed by typeshed.
- `_PushBack` (`adapters/driven/faulthandler_exit_timer.py`) goes: faulthandler's one timer, its state (the exit's
  end) and its moves (`exit_after`, the push back, the cancel, the exit set again) go to a class private to the
  module, `_FaulthandlerTimer`; `FaulthandlerExitTimer` holds one and delegates to it, and `_Beat` holds the same and
  calls its `push_back()`. **Why**: each other form breaks a rule: a public `push_back` on `FaulthandlerExitTimer`
  would let any holder arm the freeze exit outside its block, where no beat pushes it back (a latent bug); the timer
  scheduling its own beats would make the loop its state, set only inside one block (temporal coupling); the bound
  method passed today is the callback. A class private to the module is reached by the timer and its beat alone.
- `_dump_traceback_to_stderr_later` (`composition/process_composer.py`) goes: the timer passes `file=` itself, and the
  composition gives `faulthandler.dump_traceback_later`, so the other side of `DumpTracebackLater` is faulthandler
  alone.
- `LoggerFactory` goes: `CrawlComposer` writes `StdlibLogger(<Step>.__module__)` at its 14 sites; `ProcessComposer`
  loses its `logger_factory`. `ast-grep/rules/no-literal-logger-name.yml` follows: its note says
  `StdlibLogger(<Class>.__module__)` in a composer, its regex loses `(self\._)?logger_factory`, its test the cases
  naming it.
- **Tests**: `test_matchers.py` parametrizes over `get_args(NumericAttribute.__value__)` (`get_args` of a `type`
  alias is empty, and an empty parametrize is skipped, not failed), and
  `test_attr_between_unknown_attr_raises` goes (a type error now; the schema's refusal stays tested).
  `tests/support/composition/crawl_composer.py` loses `Loggers`; `test_crawl_composer.py` and
  `test_crawl_composer_searches.py` read the records of the step's logger name with `caplog`, after
  `caplog.set_level(logging.DEBUG, logger=...)`.

### Block 110, the store contracts' write refusal (D6)

- `RefuseWrites` (`tests/support/refused_writes.py`) becomes `WriteRefusal(ABC)`, `refuse_writes()`;
  `SqliteWriteRefusal` in `tests/support/adapters/driven/persistence_sqlite/refused_writes.py`. Each of the 18
  `refuse_writes` fixtures (7 contracts, 7 SQLite store tests, 4 fakes' tests) returns one; each contract calls
  `refuse_writes()`.

### Blocks 120 to 140, the tests' other helpers (D6)

- **The cut**, by package, each helper local to its module: block 120 the rows of `amule`, `coverage_checks` and
  `vex_checks`; block 130 the crawler's SQLite tests and contracts (`FileCounter`, `_HolderOpening`, `MeasuredRead`,
  the three `_Read`, `_Preparation`); block 140 the crawler's others.
- The 23 other helpers of appendix C's table C2 follow its "becomes" column: a table of lambdas a `match` on a
  `Literal` of the names (the parametrize ids unchanged); a contract's hook an abstract method of the contract; a
  measured call a `with` block; `_Reading` (`test_health_alerts.py`) and `ReadinessProbe` (`test_compose_smoke.py`)
  an abstract class with a subclass per kind, the behaviour varying.
- They stay: `ConnectionHandler`, `EnterClient`, `_LoopFactory`, `Scenario` (table C2).

### Block 150, the gate (D7)

- `ast-grep/rules/no-protocol-outside-adapters.yml`: `files: packages/*/src/**/*.py`,
  `ignores: packages/*/src/*/adapters/**/*.py`, refusing a class whose bases hold `Protocol`, `typing.Protocol` or
  `Protocol[...]` (Corrected: and `typing_extensions.Protocol`, in this rule and in `no-protocol-base`, which shares
  its regex, the holistic review's probe finding it passed; `from typing import Protocol as P` and `class X(P)` still
  pass both, the base's text alone being read, section 6's limit, which each rule's note names as the review's).
  Message: "A callback is typed by a `Protocol` only in an adapter, where the other side is not our
  code; our code is reached through its class, an abstract class, a `with` block or a `match`." Its test first,
  `ast-grep/tests/no-protocol-outside-adapters-test.yml`; `no-protocol-base` stays.
- `pyproject.toml`: `code-pattern-check`'s help names the rule; ruff's banned-api message for `Callable` ("Declare a
  callback Protocol: a Callable cannot name its parameters") says "Reach our code by its class or an abstract class;
  a function that is not ours takes a callback Protocol, in an adapter", since the old one sends an author in the
  core to what the rule refuses.
- `.claude/CLAUDE.md`, hard rules: "what it tunes is a parameter or a port", and a new bullet, "In `src`, a callback
  is typed by a `Protocol` only where the other side is not our code (`subprocess.run`, SQLite calling us), in an
  adapter: our code is reached through its class, a behaviour that varies through an abstract class, the rest
  through a `with` block or a `match`. The tests follow it, the fakes' hooks aside (the stubs and spies entry
  of `BACKLOG.md`)."
- `docs/contributing/architecture.md`, section 4: one sentence naming the rule.
- `BACKLOG.md`: "A generic way to write the tests' stubs and spies" says it takes the fakes' callback hooks.

## Appendix B. Acceptance, in detail

- **Find implementations** (Serena's `find_implementations`, pyrefly), at the last block's tip:
  `EventDispatcher/dispatch` gives `ObservabilityEventDispatcher`, `FakeEventDispatcher` and
  `FakeRefusingEventDispatcher`; `WebuiThread/relaunch` `UvicornWebuiThread` and `FakeWebuiThread`;
  `ConnectionScope/_open` the four scopes; `Progress/report` the four progress classes and `FakeProgress`;
  `ShutdownRequestReader/is_shutdown_requested` `AsyncioShutdownRequestStore`, its fake gone;
  `CopyConnector/read_only` the connector; `AppScope/open_app` `ProcessComposer` and `FakeAppScope`. On `main`
  (2026-12-10), `EventDispatch/__call__` gives `[]`. (Corrected: `ProgressLine/report` and `FakeProgressLine`,
  `CopyConnector/interruptible_reader`, the closing block's renames; `AppScope/open_app` also lists two test-local
  subclasses, `_AppScopeFailingAtItsEntry` and `_OpeningsHeldAfterTheFirst`, which the holistic review found by the
  class bases.)
- **The steps' methods without an await** (Corrected: block 25): block 25's walk prints, under `application/`,
  `LastResortAtRunEnd.__aenter__`, `__aexit__` and `StallWatch.run_once`, and nothing else.
- **The callbacks left**: C1's command prints 13 lines, each under `/adapters/`, against 31 today.
- **The rule**: `ast-grep test` on its test file; a scan of a copy of the tree (`git archive`) with a callback
  `Protocol` added under `domain/`, `application/` and `composition/` fails on the three, one added under `adapters/`
  passes; `ast-grep scan` finds nothing on the tree.
- **The tests' helpers left**: C2's command prints the 4 that stay, and 13 under `tests/fakes`.
- **The logger names**: the diff of `docs/migration-4x.md` and of the tests asserting a logger's name shows the two
  modules of section 2 and no other.
- **What must not change**: per package, the tests collected (`uv run pytest --collect-only -q -m ''`) at the base and
  at each tip, the differences being the tests appendix A removes, moves or renames, each named there; the operator's
  surfaces, `git diff origin/main...HEAD -- docs ':!docs/contributing' deploy` printing only section 2's names, and the
  tests asserting a log line's text, a notification or a metric (the dispatcher's, the notifier's, the composition's)
  keeping their assertions.

## Appendix C. Facts

Measured at `d050a7f0`, 2026-12-10.

- **C1. The callbacks of `src`**
  (`grep -rn --include='*.py' -E '^class [A-Za-z_]+(\[[^]]*\])?\(.*Protocol' packages/*/src | wc -l`): 31; outside
  `/adapters/`, 9 (`AttributeExtractor`, `Operation`, `Tick`, `WebuiThreadAlive`, `WebuiRelaunch`,
  `NotificationLeaver`, `EventDispatch`, `WebuiThreadBuilder`, `LoggerFactory`); under it, 22: 13 stay, 9 go
  (`FreeBytesMeter`, `CwdResolver` twice, `_PushBack`, `ReaderConnector`, `ShutdownCheck`, `Opening`, `AppScope`,
  `FileRead`).
- **C2. The tests' helpers**, outside `tests/fakes` and `test_fake_files.py`'s strings (the same command on
  `packages/*/tests`, `| grep -v /tests/fakes/ | grep -v test_fake_files.py`): 28; in `tests/fakes`, 14,
  `FakeRecordingEventLoop`'s `LoopCallback` among them, which block 70 removes.

| Package, file | Protocol | Becomes |
|---|---|---|
| amule `application/test_port_sync_lifecycle.py` | `RoundCallback` | an abstract class, a subclass per action between rounds |
| amule `contracts/.../monotonic_clock_contract.py` | `Action`, `ElapsedDuring` | the contract's abstract `time_followed(monotonic_clock)` |
| coverage_checks `adapters/driven/test_coverage_py_test_coverage_reader.py` | `MeasuredModulesCall` | a `with` block per coverage context |
| coverage_checks `composition/test_main.py` | `MeasuredModuleCall` | the same |
| crawler `adapters/driven/amule_api/test_amule_api_client_contracts.py` | `_Serve` | the fixture typed by `_ServedClients` |
| crawler `adapters/driven/config/test_filesystem_config_checker.py` | `ConfigCheck` | parametrized by file kind, a `match` |
| crawler `.../persistence_sqlite/test_sqlite_catalog_file_reader.py` | `FileCounter` | a `match` on the counter's name |
| crawler `.../persistence_sqlite/test_sqlite_database_connector_exclusive.py` | `_HolderOpening` | a `match` on the opening's name |
| crawler `.../persistence_sqlite/test_sqlite_source_observation_store.py` | `MeasuredRead` | a `with` block counting its body's steps |
| crawler `.../persistence_sqlite/test_sqlite_source_reader.py` | `_Read` | a `match` on the read's name |
| crawler `contracts/.../catalog_file_reader_contract.py` | `_Read` | the same |
| crawler `contracts/.../source_reader_contract.py` | `_Read` | the same |
| crawler `adapters/driven/test_faulthandler_exit_timer.py` | `_Interleaved` | the faulthandler double holding the timer to call |
| crawler `application/test_crawler_lifecycle.py` | `_JobStarted` | the test jobs call the harness's `job_started` |
| crawler `application/test_health_alerts.py` | `_Reading` | an abstract class, two subclasses |
| crawler `composition/test_crawler_composition_shutdown_bound.py` | `_Bounded` | a `with` block writing the deadline's error |
| crawler `support/refused_writes.py` | `RefuseWrites` | `WriteRefusal` (block 110) |
| crawler `support/.../persistence_sqlite/sqlite_database_connector.py` | `_Preparation` | `ConnectionPreparation(ABC)`, `prepare(connection)` |
| crawler `integration/test_compose_smoke.py` | `ReadinessProbe` | an abstract class, a subclass per kind |
| crawler `integration/test_compose_smoke.py` | `CoreStop` | a `with` block timing its body |
| crawler `test_main.py` | `_Spoiler` | a `match` on the spoiler's name |
| vex_checks `adapters/driven/test_syft_sbom_reader.py` | `SbomRead` | a `match` on the read |
| vex_checks `adapters/driving/cli/test_argparse_command_line.py` | `_ImageCheck` | a `match` on the subcommand |
| crawler `adapters/driven/amule_api/test_amule_api_client_transport.py` | `ConnectionHandler` | stays: asyncio's `start_server` calls it |
| crawler `support/adapters/driven/amule_api/entered_clients.py` | `EnterClient` | stays: `AsyncExitStack.enter_async_context` |
| crawler `support/virtual_time.py` | `_LoopFactory` | stays: pytest-asyncio calls it |
| crawler `support/child_process.py` | `Scenario` | stays: a child interpreter imports and calls it |

- **C3. Find implementations on a callback**: Serena's `find_implementations` on
  `EventDispatch/__call__` (`application/steps/observability_dispatcher.py`) gives `[]`; on `FreeSpaceMeter/free_bytes`
  it gives `ShutilFreeSpaceMeter`, `FakeBrokenFreeSpaceMeter` and `FakeFreeSpaceMeter`.
- **C4. The events' tests**: `dispatch=`/`health_dispatch=` keyword sites in the crawler's tests (`grep -rn
  --include='*.py' -E '\b(health_)?dispatch=' tests | wc -l`): 98, in 19 modules; `FakeEventDispatch()` constructions,
  72; lines reading a spy (`grep -rn --include='*.py' -E 'dispatch\.(events|suspended_before_each_event|events_of)'
  tests | wc -l`), 71; calls of the dispatch in `src` (`self\._dispatch\(`), 16 in 11 modules.
- **C5. SQLite across threads** (Python 3.13.6, SQLite 3.49.1, a scratch probe): a connection used by another thread
  than its own raises `ProgrammingError: SQLite objects created in a thread can only be used in that same thread`;
  with `check_same_thread=False` both threads use it, nothing refusing the first after a handoff. `src` sets
  `check_same_thread` nowhere (`grep -rn check_same_thread packages/crawler/src`).
- **C6. `caplog` in the crawler's tests** (`grep -rn --include='*.py' caplog packages/crawler/tests | wc -l`): 160.
