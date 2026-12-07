# Handoff: the crawler's composition in three composers, every connection in its scope (tier Spec)

Drafted by block 50's teammate from the block reports (#904, #905, #907, #908, the collapsed "Block report" of each
pull request body), its own and the lead's notes; to be corrected by the closing block (60) with the holistic review.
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
  `reading_app()`, `crawl(...)`). `CrawlComposer` (`composition/crawl_composer.py`) builds what lives while the crawl's
  databases, client and webui are open: the SQLite stores, the backoff, the file judge, the outbox, the dispatch, the
  node's health, the time limits, `works` in start order, the supervisor and `lifecycle`. `ReadingComposer`
  (`composition/reading_composer.py`) builds what lives as long as a thread that reads for the webui: the four readers
  on its two connections, the seven reading use cases as a `WebuiReads`, the console's runner and the Starlette `app`.
  Each piece is a property built once, at its first read, under a lock: `LockedCachedProperty`
  (`composition/locked_cached_property.py`), a `functools.cached_property` holding the per-attribute lock Python 3.12
  removed. `supervised_works`, `_Observability` and the run's builder functions are gone.
- **The run keeps the program's life** (D2). `run_crawler` builds the process's composer, enters in one `async with`
  the POSIX process, `AsyncioShutdownDeadline`, the catalog's and the local database's scopes, `serve_webui`, the
  client and `LastResortAtRunEnd`, resolves the node's id, asks the process's composer for the crawl's and runs its
  lifecycle; it logs each work's time limit at `DEBUG` as before.
- **The shutdown's two mechanisms left the run's module** (D3). `shutdown_bound` is `AsyncioShutdownDeadline`
  (`adapters/driven/asyncio_shutdown_deadline.py`), an async context manager: disarmed at its entry, its deadline
  armed at the shutdown's request, `ShutdownDeadlineError` raised from its own cut and from a `TimeoutError` its body
  raises once cut. `last_resort_armed_on_exit` is `LastResortAtRunEnd` (`application/steps/last_resort_at_run_end.py`),
  whose exit arms the last resort however the body ends.
- **`SqliteDatabaseConnector` opens every connection as a scope, and alone closes one** (D4; blocks 20, 50). The
  opener was renamed (block 20; its module, its tests, every name and string saying opener, `ReaderOpener` become
  `ReaderConnector`). Its openings, `database(path, scripts=..., exclusive=False)`, `catalog(path, exclusive=False)`,
  `local(path)`, `reader(path)` and `in_memory()`, return a `ConnectionScope`, entered by `with` or `async with`, which
  opens at its entry and closes at its exit however the block ends; the bare openings are private. The run, the reading
  thread, the console (a scope per query), the merge's checks (`in_memory()`), the pre-migration copy (through
  `ReaderConnector`, which now returns an `AbstractContextManager[sqlite3.Connection]`) and the merge enter scopes;
  `closing_database` is gone. The merge enters its destination on a `contextlib.ExitStack` inside the narrow `try`
  that translates its opening's errors, and closes it in the `finally` before removing a new output no source entered,
  as before. The tests' helpers return scopes (`catalog_scope`, `local_scope`, `reader_scope`, `catalog_scope_at`,
  `local_scope_at`, `catalog_scope_forcing_secure_delete_at`).
- **The webui's thread opens its two read connections at its start and closes them at its end** (D5). `reading_app()`
  opens both through `reader(...)`, builds a `ReadingComposer` on them and yields its `app`; `UvicornServerThread`
  takes `app_scope` and enters it on its own thread before serving, leaving it once uvicorn returns. Its server is
  built at construction and serves a forwarding method under `interface="asgi3"`. `ThreadReadConnections` and
  `ThreadLocalConnection` are gone; the four readers take a `sqlite3.Connection`.
- **The composers' tests drive the node through the doubles of what a composer receives** (D6): the virtual loop's
  clocks, `FakeWaker`, a loggers' factory of `FakeLogger`s, `FakeJitterGenerator`, `FakeNotifier`, the client over
  `FakeAmuleApi`, `FakeRunStateStore`, `FakeLoopWatchdog`, the test databases
  (`tests/support/composition/crawl_composer.py`); the works turn only under the composer's supervisor or lifecycle,
  and the tests read `works` for their order and time limits. The D6 grep over `tests/composition` and
  `tests/support/composition` prints nothing.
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
| 50 | (this block) | `refactor/connection-scopes` | every opening a scope, the tests included, the bare openings gone | 1 491, 74 (1 580, 80) |
| 60 | | `docs/composition-composers-wrap` | closing block | (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot at block 50's tip: 123 files, +4 405 / -3 410 outside `agents/`
  (`git diff --shortstat main...HEAD`, 2026-12-07).
- **Past the bounds by the operator's choice** (section 5): blocks 30, 40 and 50 keep each reorganization whole; block
  20 is flagged mechanical on its row. The operator accepted block 30's size when the lead reported it.
- **The workflow counts a moved file twice once git no longer pairs it as a rename** (blocks 30, 40): block 30's two
  works test modules and the support module, rewritten under 50 % alike; block 40's webui assembly moved from
  `process_composer.py` to `reading_composer.py` (104 + 165) and `FakeServingResource` renamed `FakeAppScope` (15 +
  22). To raise at Wrap.
- **Block 50's split**: `src` 210 lines in 8 files; the tests 1 276 lines in 62 files, 1 016 ignoring whitespace (the
  bodies re-indented under a `with`); `.claude` and `ast-grep` 5 lines in 4 files.
- **Departures, per block** (each as its report states it):
  - **10**: none. A first version converted only asyncio's own `TimeoutError`; the lead asked for `main`'s behaviour
    exactly, restored with its test (`bd7f629c`), one push, one run re-triggered.
  - **20**: `docs/contributing/testing.md`'s "ouvreur" renamed too, the spec naming `architecture.md` alone;
    `tach.toml` unchanged, `persistence_sqlite` one module. The migrations' logger name, `%(name)s` on stderr, follows
    the connector's module (`sqlite_database_connector`): section 2's "the same lines on stderr" to mark
    `(Corrected: ...)` (the lead's note; `no-literal-logger-name` forbids keeping the old name).
  - **30**: the glossary's `composer` named two composers until block 40 added the third; `CrawlComposer` has two
    properties appendix A does not list, `channel_parts` and `function_progress`, each shared by several kinds of work;
    the works' tests' timelines follow the real waits (backoff base 50 s, download poll 25 s, the stalls ending at
    minute 23, the client's unreachable alert still at minute 18); the channel-part test refuses both channels'
    searches, `FakeAmuleApi` refusing Kad's alone only by reaching into the fake; "the works over a client send their
    requests to it, the watches and sending none" lost its second half, the works running together; "a notifier
    meeting a bug at every send has each service send on" removed, held by `test_supervisor.py` and
    `test_notification_sender.py`; `ProcessComposer`'s tests read `engine.evaluate_file`, `notifier().services()`, a
    webui's `/health` and `local.db` through `SqliteNodeIdStore` (a D6 review item); `LockedCachedProperty`'s tests
    make their class with `type(...)`, `__set_name__` at import being credited to no test; `tach.toml` gains six driven
    ports for the composition, loses `backoff_state_writer`.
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
    the stack would have run before the close (LIFO); the tests' helpers renamed `*_scope*`, since a test's locals are
    often named `catalog`, `local` and `reader`; test names saying `open_catalog` or `open_reader` kept; the
    exclusive test's holder enters its reader's scope on an `ExitStack` the test passes.

## The holistic review's findings, and their exits

To be written by the closing block (60), over `git diff origin/main...origin/refactor/connection-scopes`.

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | `LastResortAtRunEnd` armed after a normal end, an error and a cancel (`assert [] == [datetime.tim...a(seconds=15)]`), not before the body ends (`assert [datetime.tim...a(seconds=15)] == []`, a stub arming at its entry); the deadline cutting the body (`DID NOT RAISE ShutdownDeadlineError`); a body's `TimeoutError` after the cut (leaving `pytest.raises(ShutdownDeadlineError)`) | each against a stub |
| 20 | none, no new behaviour | renamed tests keep their assertions |
| 30 | `LockedCachedProperty` (`assert 0 == 1`, `assert [None] == [(None,)]`, `DID NOT RAISE RuntimeError`; `assert 2 == 1` against a bare `cached_property`); `request_bound` (`assert datetime.timedelta(0) == datetime.timedelta(seconds=60)`); `CrawlComposer`'s 14 against `works` returning `()`; `ProcessComposer`'s 10 against stubs, 9 on their assertions; `no-literal-logger-name`'s two new cases (`Missing`) | `ProcessComposer`'s tenth, the copy before the migrations, passed on its stub |
| 40 | the server thread's scope on its thread (`assert [('enter', 'M...'MainThread')] == [('enter', 'webui')]`, three tests); the ASGI 3 trap (`'Internal Server Error' == 'ok'`, a 500 in the access log, the lifespans); `ReadingComposer`'s 8 against a bare `Starlette()`; `reading_app()` (`assert (False, False) == (True, True)`, `DID NOT RAISE StoreError`, `sqlite3.ProgrammingError` opening at the call) | |
| 50 | `ConnectionScope` against a stub opening at its creation and closing nothing: its entry opening (`assert (1, [<sqlite3...>]) == (0, [<sqlite3...>])`), the close at a `with`'s end (`assert False`), at an error (`assert [False] == [True]`), through `async with` (`assert (1, [...], False) == (0, [...], True)`), at a cancel (`assert [False] == [True]`) | the openings turned into `with` are mechanical |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader looks for how one piece is built | review item (appendix B, "Each piece built in one place") |
| A reader looks for what the crawler runs | `CrawlComposer.works`; `git grep -n 'supervised_works(' -- packages/crawler/src` empty (block 50's tip, 2026-12-07) |
| A reader opens the run's module | `grep -nE '^(async def\|def\|class) ' crawler_composition.py` prints `_print_progress` and `CrawlerComposition` alone; the nested-function scan and `grep -nE '^class _'` over `composition/` print nothing (block 50's tip, 2026-12-07) |
| A test of the node's works | the D6 grep empty over `tests/composition` and `tests/support/composition` (block 50's tip, 2026-12-07) |
| Code opens a connection to either database | `test_sqlite_database_connector_scopes.py` (block 50) |
| A reader looks for code that closes a connection | `git grep -nE 'connection\.close\(\)\|closing\(' -- packages/crawler/src` prints 4 lines of `sqlite_database_connector.py` alone: the scope's exit, the close before the reopen, the opening's and the connection's unconditional closes on failure (block 50's tip, 2026-12-07) |
| The webui's thread starts | `reading_app()`'s tests in `test_process_composer.py`; the server thread's scope on its thread (block 40) |

## What must not change

| Check | Result |
|---|---|
| The crawl as the wiring tests drive it | `git diff -w main...HEAD` on the wiring, clean stop, stop grace tests shows no assertion changed (block 50's tip, 2026-12-07); the wiring tests' openings entered by `with`, three `assert` lines re-indented inside two; the stop grace test changes one import (block 30) |
| A webui relaunched serves on new read connections | `test_served_webui.py`, its relaunch-in-a-new-scope test added by block 40 |
| The merge, the console, the migrations | `git diff -w main...HEAD` on their tests shows no `assert` line changed; the openings entered by `with` |

## The lot's counts

- **Fix-backs: one**, block 10 at the lead's request (the body's own `TimeoutError` after the cut), before block 20
  existed: **runs re-triggered: one** (`47915453762` cancelled, `47916612083`). **Cascaded rebases: none.**
- **Runs**, one `pull_request` run per pull request otherwise, each green at the time of writing (`gh run list
  --branch <head>`): #904 `47916612083`, #905 `47918527374`, #907 `47925806599`, #908 `47930216635`.
- No body called unreadable so far.

## For lot 5

- Each read thread of lot 5 opens its connections and builds its reading composer as the webui's thread does:
  `ProcessComposer.reading_app()` gives the scope, a thread of ours entering it at its start (AnyIO's worker threads,
  behind `run_in_threadpool`, offer no hook there).

## For lot 7 (the operator pages)

- The one visible change (section 2): the webui opens its read connections when its thread starts, so a database it
  cannot read keeps every page from serving, `/health` included.
- The migrations' log lines now name their logger after the connector's module, `sqlite_database_connector` (block
  20).

## Pitfalls learned

- **Serena's index is partial in the tests** (50): `rename_symbol` on the test helper `open_catalog` renamed 24 sites
  and missed every one in `test_sqlite_database_connector.py`, `test_sqlite_database_connector_exclusive.py` and four
  composition test modules; `find_referencing_symbols` on `SqliteDatabaseConnector/open_catalog` listed the two `src`
  callers and none of the tests'. The rest was renamed by a reviewed script, mypy strict over `src` and `tests`
  checking every call site. Earlier: its view of `crawler_composition.py` stale after block 10 (20); its index stale
  for `process_composer.py`, `find_referencing_symbols` raising an `IndexError` (40).
- **A Serena rename reaches the dated scripts under `agents/reference/`** (20): restored to their committed state.
- **Parameters are no symbols to pyrefly** (20, 50): `database_opener`, `open_reader` and keywords renamed by a
  whole-word replacement, mypy strict catching a missed keyword.
- **A scope left as a bare expression opens nothing, and mypy says nothing** (50): an opening expected to raise inside
  `pytest.raises` then fails `DID NOT RAISE`, and one that seeded a database leaves none. An AST scan of the tests for
  a bare scope call, or one closed at once, listed 39 to enter by `with ...: pass`; it lists none at the block's tip.
- **A `git commit` after `git mv` commits the staged renames whatever paths `git add` named** (30).
- **A callback Protocol under `src` takes no docstring** (30): `no-protocol-base` accepts `__call__` alone.
- **uvicorn 0.55 loads a bound `async def` method as ASGI 2** unless `interface="asgi3"`, failing every request and
  running no lifespan (40).
- **`/files` lists matched files only by default** (40): a test file without a decision shows nowhere.
- **`asyncio.Timeout.__aexit__` raises its `TimeoutError` only from the cut's cancel** (10); `__aexit__` typed with
  its three parameters needs `# noqa: PLR0917`, `*_exc_info: object` does not.
- **`FakeLastResortExit(on_arming=armings.append)` fails mypy** (10): `list.append`'s parameter is positional-only.
- **An `ExitStack`'s callbacks run in reverse order** (50): a removal registered after a scope's entry runs before its
  close. On Linux a WAL database unlinked before its close is still gone after it (probe, 2026-12-07), but the merge
  keeps its close first.

## Not validated

- **The Docker integration suites, `test_compose_smoke.py` included**, by any block locally; left to CI's
  `build-and-verify`, which runs `compose_integration`.

## `BACKLOG.md`

To be reconciled by block 60. Block 10 wrote the two entries the spec names (the nested-function rule, the inventory
of coined terms).

## Friction

- **Three blocks far past the bounds**, by the operator's choice: 3 741, 1 177 and 1 491 lines.
- **Serena's index** in the tests (50) and after other blocks' edits (20, 40).

## Next step

The closing block (60): the holistic review over the stack, its findings fixed, `BACKLOG.md` reconciled, this
handoff corrected (section 2's logger name marked). Then the operator reads the stack and merges it with
`gh stack merge --rebase`, the lead first rebasing it onto `main` if it moved. The lot changes what the image ships; a
release is the operator's decision, v5 planned after lots 5 to 7. Then lot 5, the webui.
