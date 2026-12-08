# Handoff: the crawler's composition in three composers, every connection in its scope (tier Spec)

Drafted by block 50's teammate from the block reports (#904, #905, #907, #908, #909, the collapsed "Block report" of
each pull request body), its own and the lead's notes; corrected by the closing block (60) with the holistic review
(`.reviews/composition-composers-holistic.md`, 0 CRITICAL, 0 MAJOR, 14 MINOR).
Spec: `agents/specs/2026-12-07-composition-composers-and-connection-scopes.md`, decisions D1 to D6, a lot inserted
before lot 5 of `agents/specs/2026-11-04-v5-release-readiness.md`. It replaces §7 of
`agents/specs/2026-07-06-monolith-consolidation.md` (the webui's reader connections thread-local, reused across
requests) and, in `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, D2's `closing_database`, D4's one
function building every work and D5's run as the only function entering a resource. The lot's base is `main` at
`5f1553d2`.

## Current state

- **Three composers build the node, one per lifetime** (D1). `ProcessComposer` (`composition/process_composer.py`)
  builds what lives as long as the process, every adapter a test replaces by a double among them: the clocks, the
  waker, the loggers' factory, the jitter generator, the exit timer, the last resort's delay, the run state, the
  shutdown requester, the POSIX process, the connector, the engine, the three in-memory stores; its methods make a new
  object at each call (`notifier()`, `amule_client(local)`, `resolve_node_id(local)`, `webui_thread()`,
  `reading_app()`, `crawl(...)`), the first two building `local.db`'s `SqliteSearchStartStore` and
  `SqliteNodeIdStore`, D1's one exception. `CrawlComposer` (`composition/crawl_composer.py`) builds what lives while
  the crawl's databases, client and webui are open: the SQLite stores, the backoff, the file judge, the outbox, the
  dispatch, the node's health, the channels' parts, the watched functions' progress, the time limits, `works` in start
  order, the supervisor and `lifecycle`. `ReadingComposer` (`composition/reading_composer.py`) builds what lives as
  long as a thread that reads for the webui: the four readers on its two connections, the seven reading use cases as a
  `WebuiReads`, the console's runner and the Starlette `app`. Each piece is a property built once, at its first read,
  under a lock: `LockedCachedProperty` (`composition/locked_cached_property.py`), a `functools.cached_property`
  holding the per-attribute lock Python 3.12 removed. `supervised_works`, `_Observability` and the run's builder
  functions are gone.
- **The run keeps the program's life** (D2). `run_crawler` builds the process's composer, enters in one `async with`
  the POSIX process, `AsyncioShutdownDeadline`, the catalog's and the local database's scopes, `serve_webui`, the
  client and `LastResortAtRunEnd`, resolves the node's id, asks the process's composer for the crawl's and runs its
  lifecycle; it logs each work's time limit at `DEBUG` as before.
- **The shutdown's two mechanisms left the run's module** (D3). `shutdown_bound` is `AsyncioShutdownDeadline`
  (`adapters/driven/asyncio_shutdown_deadline.py`), an async context manager: disarmed at its entry, its deadline
  armed at the shutdown's request, `ShutdownDeadlineError` raised from its own cut and from a `TimeoutError` its body
  raises once cut, as on `main`. `last_resort_armed_on_exit` is `LastResortAtRunEnd`
  (`application/steps/last_resort_at_run_end.py`), whose exit arms the last resort however the body ends.
- **`SqliteDatabaseConnector` opens every connection as a scope, and alone closes one** (D4; blocks 20, 50). The
  opener was renamed (block 20; its module, its tests, every name and string saying opener, `ReaderOpener` become
  `ReaderConnector`). Its openings, `database(path, scripts=..., exclusive=False)`, `catalog(path, exclusive=False)`,
  `local(path)`, `reader(path)` and `in_memory()`, return a `ConnectionScope`, entered by `with` or `async with`, which
  opens at its entry and closes at its exit however the block ends, and, never entered, warns `ResourceWarning` at its
  destruction, naming its opening and its path, which fails the test that dropped it (block 60); the bare openings are
  private, and the tests are named after the scopes (block 60). The run, the reading thread, the console (a scope per query), the merge's checks
  (`in_memory()`), the pre-migration copy (through `ReaderConnector`, which returns an
  `AbstractContextManager[sqlite3.Connection]`) and the merge enter scopes; `closing_database` is gone. The merge
  enters its destination on a `contextlib.ExitStack` inside the narrow `try` that translates its opening's errors, and
  closes it in the `finally` before removing a new output no source entered, as before. The tests' helpers return
  scopes (`catalog_scope`, `local_scope`, `reader_scope`, `catalog_scope_at`, `local_scope_at`,
  `catalog_scope_forcing_secure_delete_at`).
- **The webui's thread opens its two read connections at its start and closes them at its end** (D5). `reading_app()`
  opens both through `reader(...)`, builds a `ReadingComposer` on them and yields its `app`; `UvicornServerThread`
  takes `app_scope` and enters it on its own thread before serving, leaving it once uvicorn returns; a scope failing
  at its entry ends the thread on its logged error, and `start` returns at once. Its server is built at construction
  and serves a forwarding method under `interface="asgi3"`. `ThreadReadConnections` and `ThreadLocalConnection` are
  gone; the four readers take a `sqlite3.Connection`.
- **The composers' tests drive the node through the doubles of what a composer receives** (D6): the virtual loop's
  clocks, `FakeWaker`, a loggers' factory of `FakeLogger`s, `FakeJitterGenerator`, `FakeNotifier`, the client over
  `FakeAmuleApi` (whose `refused_search_types` refuses the search types it names, block 60), `FakeRunStateStore`,
  `FakeLoopWatchdog`, the test databases (`tests/support/composition/crawl_composer.py`); the works turn only under
  the composer's supervisor or lifecycle, and the tests read `works` for their order and time limits.
  `ProcessComposer`'s own tests read a process piece through what production calls on it (D6, corrected).
- **The glossary** gains `composer`, naming the three.

## Accepted limits

The spec's section 6 (the operator's choices, 2026-12-06 and 2026-12-07):

- A read connection the webui cannot open ends its thread at its start, before any page, `/health` and `/metrics`
  included; its watch relaunches it, each time a bug of the watch. Only a file SQLite can write but not read reaches
  this, the run opening both databases for writing first.
- A composer builds a piece at its first read, so the order of its constructions is not written; none writes but the
  node's id, which the run resolves.
- A first read waits while another thread builds a piece of the same composer, at the start only.
- The process's composer hands its pieces to each shorter-lived composer's constructor, the one relay left.
- An opening through `async with` runs on the event loop and holds it during the migrations, as before.
- Lot 5's several reading threads will each open their connections and build their reading composer; their first
  builds wait on one another, each attribute's lock shared by every instance of its composer.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #904 | `refactor/shutdown-mechanisms` | the deadline an asyncio adapter, the last resort an application step; the spec and the backlog entries | 269, 9 (240, 7) |
| 20 | #905 | `refactor/sqlite-database-connector-rename` | the opener renamed the connector; mechanical | 250, 61 (110, 56) |
| 30 | #907 | `refactor/process-and-crawl-composers` | the process's and the crawl's composers, every work built by the crawl's, the works' tests through doubles | 3 741, 23 (1 900, 17) |
| 40 | #908 | `refactor/reading-composer` | the reading thread's composer on connections the thread opens and closes, the pool removed | 1 177, 30 (650, 20) |
| 50 | #909 | `refactor/connection-scopes` | every opening a scope, the tests included, the bare openings gone | 1 491, 74 (1 580, 80) |
| 60 | (this block) | `docs/composition-composers-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | 221, 12 (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot at block 60's tip: 124 files, +4 581 / -3 437 outside `agents/`
  (`git diff --shortstat main...HEAD -- . ':!agents'`, 2026-12-08).
- **Past the bounds by the operator's choice** (section 5): blocks 30, 40 and 50 keep each reorganization whole; block
  20 is flagged mechanical on its row. The operator accepted block 30's size when the lead reported it.
- **Block 50's split**: `src` 210 lines in 8 files; the tests 1 276 lines in 62 files, 1 016 ignoring whitespace (the
  bodies re-indented under a `with`); `.claude` and `ast-grep` 5 lines in 4 files.
- **Block 60's**: the tests and the fake amuled 192 lines in seven modules (22 of them finding 7's renames, 95 of
  finding 4's scope tests); `src` 24 lines, finding 4's warning in the connector and the composers' property's
  docstring; the architecture page, `BACKLOG.md` and `.claude/rules/persistence.md` 5 lines; the spec's six marks and
  this handoff outside the counts. Past its estimate by finding 4's fix, which the operator chose in the block, the 22
  renames and the three tests' changes.
- **Departures, per block** (each as its report states it):
  - **10**: none. A first version converted only asyncio's own `TimeoutError`; the lead asked for `main`'s behaviour
    exactly, restored with its test (`bd7f629c`), one push, one run re-triggered. The spec marked at Wrap.
  - **20**: `docs/contributing/testing.md`'s "ouvreur" renamed too, the spec naming `architecture.md` alone;
    `tach.toml` unchanged, `persistence_sqlite` one module. The migrations' logger name, `%(name)s` on stderr, follows
    the connector's module (`sqlite_database_connector`): section 2 marked `(Corrected: ...)` at Wrap
    (`no-literal-logger-name` forbids keeping the old name).
  - **30**: the glossary's `composer` named two composers until block 40 added the third; `CrawlComposer` has two
    properties appendix A did not list, `channel_parts` and `function_progress`, each shared by several kinds of work
    (marked at Wrap); the works' tests' timelines follow the real waits (backoff base 50 s, download poll 25 s, the
    stalls ending at minute 23, the client's unreachable alert still at minute 18); the channel-part test refused
    both channels' searches (fixed at Wrap, finding 1); "the works over a client send their requests to it, the
    watches and sending none" lost its second half, the works running together; "a notifier meeting a bug at every
    send has each service send on" removed, held by `test_supervisor.py` and `test_notification_sender.py`;
    `ProcessComposer`'s tests read `engine.evaluate_file`, `notifier().services()`, a webui's `/health` and `local.db`
    through `SqliteNodeIdStore` (D6 marked at Wrap); `LockedCachedProperty`'s tests make their class with
    `type(...)`, `__set_name__` at import being credited to no test; `tach.toml` gains six driven ports for the
    composition, loses `backoff_state_writer`.
  - **40**: the readers' contracts run their unreadable case on a `not_a_database` fixture, a missing file now failing
    at the opening, which moved to `reading_app()`'s test; `reading_app()`'s tests in `test_process_composer.py`, the
    module `_unit-coverage-check` credits; the metrics' and the health's use cases built inside `app`, four port
    dependencies added to the composition in `tach.toml`; the console's budget constant in `reading_composer.py`;
    `architecture.md` names the reading composer; `FakeAppScope` stays in `tests/fakes/adapters/driven/`;
    `vulture_whitelist.py`'s `row_factory` line points at the connector.
  - **50**: `ConnectionScope` lives in the connector's module, its tests in
    `test_sqlite_database_connector_scopes.py`, where `closing_database`'s cancel case moved; `ReaderConnector` returns
    `AbstractContextManager[sqlite3.Connection]` (as `AppScope`), importing `ConnectionScope` making an import cycle
    through the pre-migration copier; the parameters `open_reader` of the copier and the console renamed
    `reader_connector`, so that no caller of a bare opening's name is left; the merge's `ExitStack` is not a `with`:
    its `finally` closes it before removing a new output, as `connection.close()` did, where a callback registered on
    the stack would have run before the close (LIFO; marked at Wrap); the tests' helpers renamed `*_scope*`, since a
    test's locals are often named `catalog`, `local` and `reader`; the exclusive test's holder enters its reader's
    scope on an `ExitStack` the test passes.
  - **60**: the nested-read test of `LockedCachedProperty` also counts the builds before reading through the lock
    (finding 3): daemon threads alone left its own assertion waiting on the held lock (probe below); the other
    refused-search test of `test_crawl_composer.py` takes the fake's new option too, so the module has one way to
    refuse a search; `test_open_*` names that use the verb for the module's `_open(...)` helper over `database(...)`
    are kept, finding 7 naming the four removed openings; lot 7's `BACKLOG.md` entry amended (below). Finding 4: the
    warning names `database(<path>)` for `catalog` and `local`, both opening through `database`; the scope's flag is a
    class attribute, so that `__del__` on a scope whose `__init__` never ended reads it; that case's test fails under
    its mutation through the project's unraisable-exception filter, not on its assertion.

## The holistic review's findings, and their exits

Numbered in the report's order; "spec:N" a line of the spec at block 50's tip.

| # | Finding | Exit |
|---|---|---|
| 1 | The channel-part test refused both channels' searches: M1, each search recorded on the other channel's part, left every crawl composer test green | Fixed (60): `FakeAmuleApi(refused_search_types=...)`, the test refusing Kad's alone and asserting `["channel amuled kad"]` again, red under M1 |
| 2 | No test of an app scope raising at its entry: M2, the entry moved outside the thread's `try`, left 32 tests green | Fixed (60): `test_an_app_scope_failing_at_its_entry_ends_its_thread_and_its_start_at_once`, red under M2 |
| 3 | `LockedCachedProperty`'s test threads not daemon: a read held for good would hold pytest's exit | Fixed (60): daemon threads, and the nested read's assertion counts before reading through the lock |
| 4 | A scope never entered opens nothing, and nothing refuses it (39 met in block 50) | Fixed (60), the operator's choice of a warning at destruction over the ast-grep rule (the lead: "L'avertissement à la destruction dans ce bloc, à la place de la règle ?", the operator: "Ok"): `ConnectionScope` never entered warns `ResourceWarning` at its destruction, naming its opening and path, and `pytest_settings`' `error::ResourceWarning` and `error::pytest.PytestUnraisableExceptionWarning` fail the test that dropped it. The lead's probe (a toy scope, those two filters): a bare call, `_ = opening()` and a scope put in a list each failed their test, an entered scope passed; this block's probe, a test calling `reader(...)` bare, failed on `ResourceWarning: the scope of reader(.../catalog.db) was never entered, so it opened nothing`, an entered `in_memory()` passed; the whole suite green, no test dropping a scope |
| 5 | `LockedCachedProperty`'s docstring example cannot happen (the connector is built before the webui's thread starts) | Fixed (60): the example names the engine |
| 6 | `architecture.md`: "aucune autre de ses fonctions n'en ouvre une", false of `reading_app()` | Fixed (60): no other function opens one of these resources, the webui's thread opening its own read connections |
| 7 | About twenty test names still named the removed openings | Fixed (60): 22 renamed after the scopes through Serena, 21 in `test_sqlite_database_connector.py`, 1 in `test_sqlite_catalog_copier.py` |
| 8 | `ProcessComposer`'s copy test never watched failing (block 30) | Fixed (60): M3's red line in the table below |
| 9 | spec:18, "the same lines on stderr": the migrations' logger name changed | Fixed (60): marked `(Corrected: ...)` |
| 10 | spec:214, the deadline raising "from its own cut only" | Fixed (60): marked `(Corrected: ...)` |
| 11 | spec:271, `CrawlComposer`'s properties lacking `channel_parts`, `function_progress` | Fixed (60): marked `(Corrected: ...)` |
| 12 | spec:365, the merge's removal "registered after the entry" | Fixed (60): marked `(Corrected: ...)` |
| 13 | spec:170, D1's detail contradicted by `amule_client(local)` and `resolve_node_id(local)` | Fixed (60): marked `(Corrected: ...)`, naming both methods |
| 14 | spec:179, D6's "only as `run_crawler` does" | Fixed (60): marked `(Corrected: ...)`, the clause binding the crawl's composer's works |
| Lead | The lead's probe of `test_locked_cached_property.py` at `e6b835ce`: under one lock shared by every attribute, the raising-builder test read on the main thread and waited for ever; under a lock a raising builder keeps (no `try`), all 3 tests passed, the second read re-entering the reentrant lock on the same thread | Fixed (60): each read on a daemon thread, the first alive until the second has read, the test asserting on their records alone |

The review's other checks hold: each piece built in one place, no piece of ours replaced or turned by hand, what must
not change, every resource's lifetime (the one untested path being finding 2's).

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | `LastResortAtRunEnd` armed after a normal end, an error and a cancel (`assert [] == [datetime.tim...a(seconds=15)]`), not before the body ends (`assert [datetime.tim...a(seconds=15)] == []`, a stub arming at its entry); the deadline cutting the body (`DID NOT RAISE ShutdownDeadlineError`); a body's `TimeoutError` after the cut (leaving `pytest.raises(ShutdownDeadlineError)`) | each against a stub |
| 20 | none, no new behaviour | renamed tests keep their assertions |
| 30 | `LockedCachedProperty` (`assert 0 == 1`, `assert [None] == [(None,)]`, `DID NOT RAISE RuntimeError`; `assert 2 == 1` against a bare `cached_property`); `request_bound` (`assert datetime.timedelta(0) == datetime.timedelta(seconds=60)`); `CrawlComposer`'s 14 against `works` returning `()`; `ProcessComposer`'s 10 against stubs, 9 on their assertions; `no-literal-logger-name`'s two new cases (`Missing`) | `ProcessComposer`'s tenth, the copy before the migrations, passed on its stub; watched failing at Wrap under M3, the pre-migration copier measuring 0 free bytes: `OutOfSpaceError: pre-migration copy of .../catalog.db: 0.1 GB needed in ..., 0.0 GB free, 0.1 GB to free; nothing written`, with three wiring tests (4 failed, 32 passed) |
| 40 | the server thread's scope on its thread (`assert [('enter', 'M...'MainThread')] == [('enter', 'webui')]`, three tests); the ASGI 3 trap (`'Internal Server Error' == 'ok'`, a 500 in the access log, the lifespans); `ReadingComposer`'s 8 against a bare `Starlette()`; `reading_app()` (`assert (False, False) == (True, True)`, `DID NOT RAISE StoreError`, `sqlite3.ProgrammingError` opening at the call) | |
| 50 | `ConnectionScope` against a stub opening at its creation and closing nothing: its entry opening (`assert (1, [<sqlite3...>]) == (0, [<sqlite3...>])`), the close at a `with`'s end (`assert False`), at an error (`assert [False] == [True]`), through `async with` (`assert (1, [...], False) == (0, [...], True)`), at a cancel (`assert [False] == [True]`) | the openings turned into `with` are mechanical |
| 60 | the channel-part test, against the fake's option as a stub refusing nothing (`assert [] == ['channel amuled kad']`), then under M1 (`assert ['channel amuled ed2k'] == ['channel amuled kad']`); the failing scope's entry under M2 (`assert ['webui not s...t within 5 s'] == ['webui threa... on an error']`); the nested read under a lock shared by every attribute (`assert 0 == 1`, then exit status 1; without the daemon thread, 124 under `timeout 30`; before the reorder, 124 under `timeout 60`, the assertion reading `inner`); the lead's two mutations on the raising-builder test, a lock kept by a raising builder (`assert (0, 1) == (1, 2)`, 1 failed, 2 passed, status 1) and one lock shared by every attribute (`assert [] == ["a builder's bug"]`, with the nested read's `assert 0 == 1`, 2 failed, status 1); finding 4 against a stub `__del__` warning nothing (`assert ([], []) == (['the scope ...nothing'], [])`, and `assert [] == ['the scope o...ened nothing']` for the connector's three openings), against a `__del__` warning whether entered or not (`assert ['the scope o...ened nothing'] == []`, the three endings of an entered scope), against the flag without its class default (`AttributeError: 'ConnectionScope' object has no attribute '_awaits_its_entry'`, through `PytestUnraisableExceptionWarning`) | each mutation restored with `git checkout`, the tests green after |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader looks for how one piece is built | review item (appendix B, "Each piece built in one place"): holds, the holistic review |
| A reader looks for what the crawler runs | `CrawlComposer.works`; `git grep -n 'supervised_works(' -- packages/crawler/src` empty (block 60's tip, 2026-12-08) |
| A reader opens the run's module | `grep -nE '^(async def\|def\|class) ' crawler_composition.py` prints `_print_progress` and `CrawlerComposition` alone; the nested-function scan and `grep -nE '^class _'` over `composition/` print nothing (block 60's tip, 2026-12-08) |
| A test of the node's works | the D6 grep empty over `tests/composition` and `tests/support/composition` (block 60's tip, 2026-12-08); the review found no piece reached under another name |
| Code opens a connection to either database | `test_sqlite_database_connector_scopes.py` (block 50) |
| A reader looks for code that closes a connection | `git grep -nE 'connection\.close\(\)\|closing\(' -- packages/crawler/src` prints 4 lines of `sqlite_database_connector.py` alone: the scope's exit, the close before the reopen, the opening's and the connection's unconditional closes on failure (block 60's tip, 2026-12-08) |
| The webui's thread starts | `reading_app()`'s tests in `test_process_composer.py`; the server thread's scope on its thread (block 40), its failing entry (block 60) |

## What must not change

| Check | Result |
|---|---|
| The crawl as the wiring tests drive it | `git diff -w main...HEAD` on the wiring, clean stop, stop grace tests shows no assertion changed (block 50's tip, 2026-12-07; block 60 touches none of them); the wiring tests' openings entered by `with`, three `assert` lines re-indented inside two; the stop grace test changes one import (block 30) |
| A webui relaunched serves on new read connections | `test_served_webui.py`, its relaunch-in-a-new-scope test added by block 40 |
| The merge, the console, the migrations | `git diff -w main...HEAD` on their tests shows no `assert` line changed; the openings entered by `with`; block 60 renames one merge test (finding 7) |

## The lot's counts

- **Fix-backs: one**, block 10 at the lead's request (the body's own `TimeoutError` after the cut), before block 20
  existed. **Cascaded rebases: none.** **Runs re-triggered: one** (`47915453762` cancelled, `47916612083`), for six
  blocks.
- **Runs**, one `pull_request` run per pull request otherwise, each green at its first try, `build-and-verify` on
  amd64 and arm64 included, which runs the compose, API, download and orchestration integration suites (`gh run
  list --branch <head>`, 2026-12-08): #904 `47916612083`, #905 `47918527374`, #907 `47925806599`, #908
  `47930216635`, #909 `47934747939`.
- No body called unreadable so far.

## For lot 5

- Each read thread of lot 5 opens its connections and builds its reading composer as the webui's thread does:
  `ProcessComposer.reading_app()` gives the scope, a thread of ours entering it at its start (AnyIO's worker threads,
  behind `run_in_threadpool`, offer no hook there).

## For lot 7 (the operator pages)

- The one visible change (section 2): the webui opens its read connections when its thread starts, so a database it
  cannot read keeps every page from serving, `/health` included. Its `BACKLOG.md` entry now names it.
- The migrations' log lines now name their logger after the connector's module, `sqlite_database_connector` (block
  20).

## Pitfalls learned

- **Serena's index is partial in the tests** (50): `rename_symbol` on the test helper `open_catalog` renamed 24 sites
  and missed six test modules, every site in `test_sqlite_database_connector.py`,
  `test_sqlite_database_connector_exclusive.py` and four composition test modules; `find_referencing_symbols` on
  `SqliteDatabaseConnector/open_catalog` listed the two `src` callers and none of the tests'. The rest was renamed by a
  reviewed script, mypy strict over `src` and `tests` checking every call site.
- **Serena's index goes stale after edits made outside it**: its view of `crawler_composition.py` after block 10
  (20); `process_composer.py`, `find_referencing_symbols` raising an `IndexError` (40); at block 60's start, pyrefly
  saw the support modules' `*_scope*` helpers missing. Opening the file through
  `get_diagnostics_for_file` refreshes it.
- **A Serena symbol rename reaches the dated scripts under `agents/reference/`** (20): nine scripts of
  `2026-11-04-v5-audit-instruments/`, restored to their committed state.
- **Parameters are no symbols to pyrefly** (20, 50): `database_opener`, `open_reader` and keywords renamed by a
  whole-word replacement, mypy strict catching a missed keyword.
- **A scope left as a bare expression opens nothing, and mypy says nothing** (50): an opening expected to raise inside
  `pytest.raises` then fails `DID NOT RAISE`, and one that seeded a database leaves none. An AST scan of the tests for
  a bare scope call, or one closed at once, listed 39 to enter by `with ...: pass`; it lists none at block 50's tip.
  Since block 60 the scope warns at its destruction and the tests' filters fail the test that dropped it.
- **uvicorn 0.55 loads a bound `async def` method as ASGI 2** unless `interface="asgi3"`, failing every request and
  running no lifespan (40).
- **A thread started after another ended may take its id, which an `RLock` holds as its owner** (60: a probe on
  CPython 3.14.9, and on 3.13.6 a first version of the raising-builder test passing under the leak): a lock leaked by
  the first thread lets the second in, so a test of a kept lock reads on a thread started while the first is alive.
- **A test of a read held for good must not read through that lock in its own assertion** (60): the main thread then
  waits for ever, daemon threads or not; and a non-daemon thread left waiting holds the interpreter's exit.
- **`git checkout` restoring a mutated file also drops an edit made to it before the mutation** (60): the docstring's
  fix was lost so, and found by the measure's file list. Commit an edit before mutating its file.
- **A `git commit` after `git mv` commits the staged renames whatever paths `git add` named** (30).
- **A callback Protocol under `src` takes no docstring** (30): `no-protocol-base` accepts `__call__` alone.
- **`/files` lists matched files only by default** (40): a test file without a decision shows nowhere.
- **`asyncio.Timeout.__aexit__` raises its `TimeoutError` only from the cut's cancel** (10); `__aexit__` typed with
  its three parameters needs `# noqa: PLR0917`, `*_exc_info: object` does not.
- **`FakeLastResortExit(on_arming=armings.append)` fails mypy** (10): `list.append`'s parameter is positional-only.
- **An `ExitStack`'s callbacks run in reverse order** (50): a removal registered after a scope's entry runs before its
  close. On Linux a WAL database unlinked before its close is still gone after it (probe, 2026-12-07), but the merge
  keeps its close first.

## Not validated

- **The Docker integration suites by any block locally**: continuous integration ran them green on each pull request
  (above).
- **A node running the lot**: the deployed node stays stopped until v5; the webui's one visible change, a database it
  cannot read, is held by the unit tests alone.

## `BACKLOG.md`

Reconciled by block 60. No entry ships with this lot. Block 10's two entries stay open: the nested-function rule
(Technical improvements) and the inventory of coined terms (Debt). Lot 7's entry names the two composition lots and
this lot's visible change, as the previous lot's Wrap named its last-resort exit there (`bb62fa3b`). The spec's other
adjacent items keep their text. Finding 4 takes no entry: fixed in the block, the operator's choice.

## Friction

- **The workflow's measurement counts a moved file twice once git no longer pairs it as a rename** (blocks 30, 40):
  block 30's two works test modules and the support module, rewritten under 50 % alike; block 40's webui assembly
  moved from `process_composer.py` to `reading_composer.py` (104 + 165) and `FakeServingResource` renamed
  `FakeAppScope` (15 + 22, 22 as a rename). For the operator: a move then reads as large as a deletion and a rewrite.
- **Three blocks far past the bounds**, by the operator's choice: 3 741, 1 177 and 1 491 lines.
- **Serena's index** in the tests (50) and after other blocks' edits (20, 40, 60).

## Next step

The operator reads the stack and merges it with `gh stack merge --rebase`, the lead first rebasing it onto `main` if it
moved. The lot changes what the image ships; a release is the operator's decision, v5 planned after lots 5 to 7. Then
lot 5, the webui.
