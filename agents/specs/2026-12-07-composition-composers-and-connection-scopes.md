# The crawler's composition in three composers, every connection in its scope

Tier Spec, a lot inserted before lot 5 of `agents/specs/2026-11-04-v5-release-readiness.md`, settled with the operator
in its Discuss on 2026-12-06 and 2026-12-07; the operator chose every decision below. The facts are measured at
`5f1553d2` (appendix C).

## 1. In short

The previous lot made the crawl's run read top to bottom, but its assembly is still hard to follow: pieces travel from
function to function, 28 of them as parameters of the one that builds the works, and the composition's module mixes
constants, three mechanisms with their own logic, a private class that only carries six objects, a class with two
private builder methods, six builder functions beside it and two nested functions. This lot builds the node in three
composers, one per lifetime, moves the shutdown's two mechanisms out of the run's module, and binds every SQLite
connection to its close through one connector, each thread of the webui that reads holding its own.

## 2. What the operator will see

Nothing: the same crawl, webui, merge and console, the same lines on stderr (Corrected: the migrations' logger is
named after the connector's module) and exit codes. The webui now opens its read connections when its thread starts,
not at its first page: a database it cannot read then keeps every page from serving, `/health` included, where today
the pages that read it fail alone (section 6).

## 3. Decisions

- **D1. Three composers build the node, one per lifetime (the process, the crawl, a reading thread of the webui), each
  piece a property built once, at its first read, under a lock.** *Each piece is then defined in one place and read
  where it is needed, instead of relayed from function to function: the composer of Seemann and van Deursen's Pure
  DI, which sorts objects by lifetime.* Blocks 30, 40.
- **D2. `run_crawler` keeps the program's life: it enters the resources in its one `async with`, resolves the node's
  id, asks the process's composer for the crawl's and runs its lifecycle.** *The order that matters stays written in
  one place, and the node's id, the one construction that writes, is resolved there rather than at a first read.*
  Block 30.
- **D3. The shutdown's deadline becomes an asyncio adapter, and the last resort armed at the run's end a step of the
  application.** *Neither is composition. The deadline reschedules asyncio's timer on `loop.time()`, a reading of a
  clock, which only a clock adapter may do; the last resort uses its port alone.* Block 10.
- **D4. `SqliteDatabaseConnector` replaces the opener: each opening returns a scope, entered by `with` or
  `async with`, which closes its connection at its exit, and no other code closes one.** *Its five users closed their
  connections in four ways, and the composition kept a helper because `async with` refuses `contextlib.closing`.*
  Blocks 20, 50.
- **D5. A thread that reads the webui opens its two connections at its start, builds its reading composer on them and
  closes them at its end; the webui's thread is today the one such thread.** *The readers no longer fetch their
  thread's connection at each read, a Captive Dependency in Seemann's terms, and lot 5's read threads will each enter
  the same scope.* Block 40.
- **D6. A composer receives the longer-lived pieces it uses, and the composition's tests check only its decisions,
  through the paths production uses.** *A hexagon is tested through the same ports as production, a test adapter at
  each (Cockburn), with no entry of the tests' own (a Test Hook, in Meszaros' terms).* Block 30.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks and tests that hold them: appendix B.

### Reading the composition

- **A reader looks for how one piece of the node is built.** One property or method of the composer of its lifetime
  builds it, reading the pieces it needs from that composer. *Today: the run's body, one of seven functions or two
  methods, the pieces passed by up to 28 parameters.*
- **A reader looks for what the crawler runs.** One property of the crawl's composer builds every work, each by its
  class, in the order the supervisor starts them. *Today: a function of its own module, taking 28 parameters.*
- **A reader opens the run's module.** It holds the run alone: no mechanism with its own logic, and no nested
  function or private class anywhere in the composition. *Today: three mechanisms beside the run, two nested
  functions, one private class.*

### The composers' tests

- **A test of the node's works.** It builds the crawl's composer with doubles of what it receives (clocks, loggers,
  randomness, notifier, the client over a fake amuled, the webui's watch callbacks, test databases), drives the node
  through them and reads what it did through them: the loggers' lines, the open alerts, the notifier's sends; what no
  double sees, the works, their order and their time limits, it reads in the works the composer produces. The works
  turn only under the composer's supervisor or lifecycle, on the tests' virtual loop. It checks a decision of the
  composition, never a behaviour a piece's own tests hold. *Today: it replaces the event dispatch and the node's
  health with spies, fills the notifications' outbox, builds the supervisor itself and takes works' turns by hand.*

### The connections

- **Code opens a connection to either database.** It enters a scope the connector gives, whose exit closes the
  connection however the block ends. *Today: the connection is returned bare.*
- **A reader looks for code that closes a connection.** Only the connector does. *Today: the merge, the console, the
  per-thread pool and the composition each close their own, and the pre-migration copy through `closing`.*

### The webui

- **The webui's thread starts.** It opens its two read connections, builds its pages' reads on them, and closes both
  when it ends. *Today: each is opened at the first read, and only the connection of the thread that leaves the pool
  is closed.*

### What must not change

- The crawl as the wiring tests drive it: their assertions pass unchanged.
- A webui relaunched after its thread ended serves on new read connections.
- The order the run's resources open and close in, the stop's lines on stderr and its exit codes.
- The merge: its destination held exclusively, a new output removed when no source entered it, its error messages.
- The console: read-only, its time budget, its row cap, a connection per query.
- The migrations, their pre-migration copies, and an opening interrupted by a shutdown request.
- Every webui page and route.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/shutdown-mechanisms` | the deadline an asyncio adapter, the last resort an application step; the spec and the backlog entry in its first commit | 240 lines, 7 files |
| 20 | `refactor/sqlite-database-connector-rename` | the opener renamed the connector, nothing else; mechanical | 110 lines, 56 files |
| 30 | `refactor/process-and-crawl-composers` | the process's and the crawl's composers, every work built by the crawl's, the works' tests through doubles of what it receives | 1 900 lines, 17 files |
| 40 | `refactor/reading-composer` | the reading thread's composer on connections the thread opens and closes, the pool removed | 650 lines, 20 files |
| 50 | `refactor/connection-scopes` | every opening a scope, the tests included, the bare openings gone | 1 580 lines, 80 files |
| 60 | `docs/composition-composers-wrap` | closing block | 40 lines, 3 files |

One stack from `main`, one block per operation: the operator chose to keep each reorganization whole past the bounds
of `agents/workflow.md` rather than cut it, since a cut reorganization reads no easier and leaves transitions between
its parts (2026-12-07). The two mechanisms leave first (10), so the composers are written without them; the rename
(20) comes before the composers so that no later block touches the opener's name. The reading composer (40) opens its
connections through `contextlib.closing` until the scopes (50) replace every bare opening, the one transition, named
in both pull requests: the other order needs one too, the per-thread pool keeping a bare opening for a block, since it
opens a connection per thread lazily and cannot hold a scope. The estimates are a Sonnet agent's, from the files each
row touches at `5f1553d2`; rows 30 and 40 add what D6 and the reading composer cost on top of them.

## 6. Limits and scope

### Accepted limits

- A read connection the webui cannot open ends its thread at its start, before any page, `/health` and `/metrics`
  included; its watch relaunches it, each time a bug of the watch. Today the pages reading that database fail alone.
  The run opens both databases for writing before the webui, so only a file SQLite can write but not read reaches
  this.
- A composer builds a piece at its first read, so the order of its constructions is not written. None of them writes
  but the node's id, which the run resolves (D2).
- A first read waits while another thread builds a piece of the same composer: only at the start, when the webui's
  thread reads the process's pieces while the run reads them too.
- The process's composer hands its pieces to each shorter-lived composer's constructor: the one relay left, which
  states what each lifetime receives and so what its tests replace.
- An opening through `async with` runs on the event loop and holds it during the migrations, as today.
- Several threads reading arrive with lot 5, each opening its connections and building its reading composer as the
  webui's thread does. Their reading composers'
  first builds then wait on one another, each attribute's lock being shared by every instance of its composer, the
  contention Python 3.12 removed the lock for; they happen once per thread, at its start.

### Decisions replaced

- §7 of `agents/specs/2026-07-06-monolith-consolidation.md`, the webui's reader connections "thread-local and reused
  across requests": each thread that reads holds its own for its life, reused across its reads (D5).
- In `agents/specs/2026-12-05-composition-read-top-to-bottom.md`: D2's `closing_database`, replaced by the connector's
  scopes (D4); D4's one function building every work, now one property of the crawl's composer (D1); D5's run as the
  only function entering a resource, still true of the run's, the webui's thread opening its own connections (D5).

### Adjacent backlog items

- **Lot 5, the webui**: each of its read threads opens its connections and builds its reading composer as the webui's
  thread does after this lot (D14 of the umbrella spec).
- **New entry, Technical improvements**: an ast-grep rule refusing every nested function, in every package (the
  operator, 2026-12-07); written by block 10.
- **New entry, Debt**: an inventory of the project's coined terms, to limit them where they are needed, remove them
  where they are not, and keep new ones from appearing (the operator, 2026-12-07, refusing this lot's `read scope`
  and `connector` in the glossary); written by block 10.
- **Multi network, stage 5**: a second client becomes a piece of the process's composer, its works built by the
  crawl's.
- **Lot 7, the migration guide and the docs**: its troubleshooting page may name the one visible change (section 2),
  a webui that serves nothing while a database cannot be read.
- **Sort the files view by first seen**: its reader, `SqliteCatalogFileReader`, takes a connection after block 40; its
  queries are untouched.
- **A generic way to write the tests' stubs and spies**: D6 removes the composers' tests' spies of our own pieces;
  the doubles of outside systems they keep are that entry's subject, untouched.
- **Lot 6**, **test quality**, **mutation testing in the gate**, **contract tests for the fakes of outside systems**,
  **no wait left unarmed in a session**, **the webui in the visitor's time zone**, **a rule test naming no rule fails
  the gate**, **`merge` refuses a source whose schema is not the node's**: untouched; the last concerns the merge's
  checks, which block 50 moves into a scope without changing what they check.

## Appendix A. Design, block by block

### The decisions, in detail

- **D1.** The process's composer makes every adapter a test replaces by a double, those the run enters included (the
  client, the webui's threads, the notifiers), so that the other composers receive them (D6); an adapter built on a
  shorter lifetime's connection or path, a SQLite store or reader, is built by that lifetime's composer
  (Corrected: `ProcessComposer.amule_client(local)` and `resolve_node_id(local)` build `SqliteSearchStartStore` and
  `SqliteNodeIdStore` on the run's `local.db`, the client being entered before the crawl's composer exists). The lock
  keeps a piece from being built twice when two threads read it first at once, the run and the webui's thread on the
  process's composer, which the standard `cached_property` no longer prevents since Python 3.12.
- **D5.** The per-thread pool worked around a Captive Dependency: readers built once, holding a connection that
  belongs to one thread. Lot 5's read threads enter the same scope provided they are threads of ours, each entering
  its scope at its start: AnyIO's worker threads, behind Starlette's `run_in_threadpool`, offer no hook there.
- **D6.** The composition's decisions are the works, their order, their time limits and the pieces they share. Its
  tests drive the node through its ports, observe through the doubles of what a composer receives, and use what the
  composer produces only as `run_crawler` does (Corrected: the clause binds the crawl's composer's works, a process
  piece being read through what production calls on it, such as `engine.evaluate_file`): they read its works, which
  alone show what no double sees (their order, their time limits), and run its supervisor or its lifecycle. A
  behaviour of one of our pieces stays with that piece's own tests. A test that spied on one of our pieces, filled its
  outbox, built its supervisor or took a work's turn itself checked a path the node never runs.

### Names

- `ProcessComposer`, `composition/process_composer.py`: what lives as long as the process (D1).
- `CrawlComposer`, `composition/crawl_composer.py`: what lives while the crawl's databases, client and webui are open,
  its works included (D1).
- `ReadingComposer`, `composition/reading_composer.py`: what lives as long as a reading thread of the webui (D1, D5).
- `LockedCachedProperty`, `composition/locked_cached_property.py`: the composers' property decorator (D1), a subclass
  of `functools.cached_property` holding the lock Python 3.12 removed from it, one per attribute as it was.
- `LoggerFactory` and `AppScope`, callback Protocols (`collections.abc.Callable` is banned): the loggers' factory a
  composer receives, a name giving a `Logger` (`StdlibLogger` itself); and `UvicornServerThread`'s `app_scope`, giving
  the context manager that yields the app.
- `AsyncioShutdownDeadline`, `adapters/driven/asyncio_shutdown_deadline.py`: `shutdown_bound` as a class (D3), after
  its system and the glossary's `deadline`, the shutdown's; beside `AsyncioRunStateStore` and `AsyncioWaker`. Like
  `UvicornServerThread`, it implements no port: the composition enters it.
- `LastResortAtRunEnd`, `application/steps/last_resort_at_run_end.py`: `last_resort_armed_on_exit` as a class (D3).
- `SqliteDatabaseConnector`, `adapters/driven/persistence_sqlite/sqlite_database_connector.py`: `SqliteDatabaseOpener`
  renamed (D4). `ConnectionScope`, the class of its scopes. `ReaderConnector`, the `ReaderOpener` protocol renamed.
- `WebuiReads`, `adapters/driving/webui/webui_reads.py`: the webui's seven reading use cases, which a reading
  composer builds (D5).
- The glossary gains `composer` alone (block 30), the literature's word for the objects D1 introduces:
  `ProcessComposer`, `CrawlComposer`, `ReadingComposer`, the composition's objects that each build the node's objects
  of one lifetime: the process, the crawl, a reading thread of the webui; each object once, at its first read, from
  the longer-lived ones it receives, the process's making every adapter a test replaces by a double. Never: `wiring`,
  `container`, `locator`. The connector and a reading thread's connections get no entry: the operator refused coined
  terms in the glossary (2026-12-07).

### Block 10, the shutdown's two mechanisms out of the run's module

- `shutdown_bound` becomes `AsyncioShutdownDeadline(deadline_seconds=..., run_state_reader=...)`, an async context
  manager with its own `tach.toml` entry; its nested `arm_when_requested` becomes a method. Behaviour kept: disarmed
  at the entry, its deadline armed at the shutdown's request, `ShutdownDeadlineError` raised from its own cut only
  (Corrected: and from a `TimeoutError` its body raises once cut, as on `main`).
- `last_resort_armed_on_exit` becomes `LastResortAtRunEnd(last_resort_exit, delay=...)`, whose exit arms the last
  resort however the body ends.
- The run's `async with` enters both where it entered the functions.
- Tests: of `tests/composition/test_crawler_composition_shutdown_bound.py`'s 11 tests, the 2 of `shutdown_bound` move
  to the deadline's own tests; the 9 that stop the run in a child process stay with the composition.
  `LastResortAtRunEnd` gets its own tests on `FakeLastResortExit`: armed with its delay after a normal end, an error
  and a cancel, never before the body ends.
- `BACKLOG.md`, two entries linking this spec's section 6: Technical improvements, the nested-function rule; Debt,
  the inventory of the coined terms.
  `docs/contributing/architecture.md` names the deadline's class in place of `shutdown_bound`.

### Block 20, the connector's name

- Serena renames `SqliteDatabaseOpener` to `SqliteDatabaseConnector`, and its module, its test modules and the tests'
  helper module after it; `.claude/rules/persistence.md`, `.claude/rules/merge.md` (its paths and its text), the
  path-scoped table of `.claude/CLAUDE.md`, `ast-grep/rules/no-sqlite-connect.yml` and
  `docs/contributing/architecture.md` follow. No method changes.
- Every other name and string saying opener for it follows too: the parameters and locals `database_opener` and
  `opener`, the tests' helpers `database_opener_*`, `_database_opener`, `requested_by_the_opener`, `opener_logger`,
  `ReaderOpener` and `reader_opener.py` (renamed `ReaderConnector` and `reader_connector.py`, block 50 changing what
  it returns), the test `test_the_forcing_opener_closes_its_connection_when_migrating_fails`, and the strings Serena
  never renames (`pyproject.toml:111`, `ast-grep/tests/no-sqlite-connect-test.yml`, the docstrings of
  `migration_scripts.py` and `sqlite_sql_executor.py`, the comment of `sqlite_pre_migration_copier.py:241`).
  After the block, `git grep -niowE '[a-z_]*opener[a-z_]*'`
  over `packages`, `ast-grep`, `.claude` and `pyproject.toml` prints urllib's openers alone (`url_opener`,
  `build_opener`, `OpenerDirector`, the clients' `*_url_opener`) and the `opener` handle of
  `ast-grep/tests/core-builtins-test.yml`.
- Mechanical, flagged: it may pass the bounds, every hunk a rename.

### Block 30, the process's and the crawl's composers

- `LockedCachedProperty[T]`, a subclass of `functools.cached_property[T]`, used as `@LockedCachedProperty`: its
  `__get__` takes the attribute's lock, created in `__set_name__`, at the class's creation, and calls
  `cached_property.__get__`, which
  finds a value another thread built meanwhile or builds and stores it; once stored, the value shadows the descriptor
  and later reads take no lock. The storage stays `cached_property`'s, so no code of ours touches an instance's
  `__dict__` (`no-dynamic-attribute`). A builder that raises stores nothing. No deadlock: each attribute's lock is
  held only while its own builder runs, a builder reads only its own composer's attributes, which form no cycle, and a
  shorter-lived composer receives its pieces in its constructor. `__get__` keeps the base's two `@overload`s (one
  signature fails `mypy --strict` with `[override]`); `__get__` and `__set_name__` keep the descriptor protocol's
  signatures, under the `# noqa: PLR0917` their precedents carry (`app.py:560`). Its own tests: one build under two
  threads reading first at once, a nested read, a raising builder retried at the next read.
- `ProcessComposer(config, loop=asyncio.get_running_loop(), webui_address=..., amule_api_address=...,
  amule_api_timeout_seconds=...)`; the run state is built on that loop, whichever thread reads it first. Properties:
  the clocks, the waker, the loggers' factory (`StdlibLogger`), the jitter generator, the exit timer, the last
  resort's delay, the run state, the shutdown requester, the POSIX process, the connector, the engine, the three
  in-memory stores. Methods, a new object at each call: `notifier()`; `amule_client(local)`; `resolve_node_id(local)`;
  `webui_thread()`, for the served webui's relaunch; `crawl(catalog=..., local=..., amule_client=..., webui=...,
  node_id=...)`, the crawl's composer built on its own pieces and those resources. The composition's constants move
  to the composer that reads them, `LAST_RESORT_MARGIN_SECONDS` and the client's name to `process_composer.py`, the
  tests importing them from there.
- `CrawlComposer`'s constructor takes the config, the client's name, both connections, the entered client, the
  webui's thread watch's two callbacks (`WebuiThreadAlive`, `WebuiRelaunch`, the served webui's `is_alive` and
  `relaunch`), the node's id, and from the process: the clocks, the waker, the loggers' factory, the jitter generator,
  the engine, the three in-memory stores, the run state, the loop watchdog and two notifiers (the works' and the last
  sends'). Its properties: the SQLite stores, the backoff, the file judge, the outbox, the dispatch, the node's health,
  the notification services' parts, the time limits, `works`, the supervisor and `lifecycle` (Corrected: and
  `channel_parts` and `function_progress`, each shared by several kinds of work); each logger made by the factory from
  its class's `__module__`. The time limits read the request bound from the client, which makes it a
  public property (`AmuleApiClient.request_bound`), so the limits and the client's bound have one source.
- `ast-grep/rules/no-literal-logger-name.yml` extends to the loggers' factory, whose calls replace `StdlibLogger`'s in
  the composition. `docs/contributing/architecture.md` names the crawl's composer in place of `supervised_works`.
- `supervised_works`'s body becomes `CrawlComposer.works`, in start order, each kind of work built by a method of its
  own (the status reading, the tracking, the searches, the stall watch, the notifier's works);
  `composition/supervised_works.py` goes, and so do `_Observability`, `_observability`, `_lifecycle`,
  `_notification_senders` and `_backoff_policy`.
- `CrawlerComposition` keeps its constructor, `run_crawler` and `_print_progress`; `_amule_api_client`,
  `_webui_thread`, the nested `build_webui_thread`, `_database_opener` and `_notifier` go. The run reads:

```python
composer = ProcessComposer(config, loop=asyncio.get_running_loop(), webui_address=..., amule_api_address=..., ...)
async with (
    composer.posix_process,
    AsyncioShutdownDeadline(deadline_seconds=..., run_state_reader=composer.run_state_store),
    closing_database(composer.connector.open_catalog(catalog_path)) as catalog,
    closing_database(composer.connector.open_local(local_path)) as local,
    serve_webui(composer.webui_thread) as webui,
    composer.amule_client(local) as amule_client,
    LastResortAtRunEnd(composer.exit_timer, delay=composer.last_resort_delay),
):
    node_id = composer.resolve_node_id(local)
    crawl = composer.crawl(catalog=catalog, local=local, amule_client=amule_client, webui=webui, node_id=node_id)
    await crawl.lifecycle.run()
```

- The run logs each work's time limit as today.
- Tests (D6): the support module, renamed `tests/support/composition/crawl_composer.py`, builds a `CrawlComposer` from
  the tests' doubles of what it receives: the virtual loop's clocks (`FakeLoopWallClock`, `FakeLoopMonotonicClock`),
  `FakeWaker`, a loggers' factory whose `FakeLogger`s the test reads, `FakeJitterGenerator`, `FakeNotifier`, the
  client over `FakeAmuleApi`, the watch's callbacks (`lambda: True` and a relaunch never called, as today), a
  `FakeRunStateStore` and a `FakeLoopWatchdog`, the test databases. The tests run the works through the composer's
  `supervisor` or `lifecycle`, on the virtual loop, never a supervisor of their own nor a work's turn by hand
  (`run_once`); they read the
  composer's `works` for the decisions no double sees: the works, their order, their time limits.
- Each of today's tests in `tests/composition/test_supervised_works*.py` keeps the composition's decision it checks,
  driven and read through the doubles: the works and their order; their time limits (a search cut at its own, the
  client given a 10 s request bound); the status reading and the searches recording a channel on one part; the stall
  watch over the crawl and the downloads; one sending work per service, one service's held sends holding none of
  another's (the notifier's sends per service, the notifications born of the node's own events: a search answer the
  matcher rates at `notify` through `FakeAmuleApi`, a tier rise for the community, before amuled unreachable, an
  alert for the operations); one service's bugs alerting on its own work.
  An alert's opening and end are read as the difference
  of the open alerts' store between two instants of the virtual loop, each `OpenAlert` carrying the events
  dispatched; a part's change of
  health in the node's health's log lines. What a test checks of one piece alone, the outbox's entries per service,
  the supervisor's spacing of bugs, stays with that piece's own tests, which hold it today
  (`tests/application/steps/test_notification_sender.py`, `test_supervisor.py`).
- Their modules are renamed `test_crawl_composer*.py`, its own tests, which also run `lifecycle` and every property
  the works do not read. `ProcessComposer` gets its own, `tests/composition/test_process_composer.py`, running each
  property and method, since the gate's `_unit-coverage-check` credits a module with its own tests' runs alone.
- Glossary: `composer`.

### Block 40, the reading composer

- `ReadingComposer`'s constructor takes the config, the two read connections, and from the process: the connector
  (for the console's connection per query), the engine, the clocks, the three in-memory stores and the shutdown
  requester. Its properties: the four readers on the connections, the seven reading use cases as a `WebuiReads`, the
  console's runner, and `app`, the Starlette app built on them.
- `WebuiReads`, a frozen dataclass of the seven reading use cases (the crawl's summary, the node, the files list and
  page, the sources list and page, a source name's page); `build_app` takes `reads` in their place. The restart, the
  console, the metrics and the health stay parameters: they read no connection of the scope.
- `ProcessComposer.reading_app()`, a `contextmanager`: opens both read connections (through
  `contextlib.closing` until block 50), builds a `ReadingComposer` on them and its own pieces, yields its `app`.
  `webui_thread()` gives it to the thread.
- `UvicornServerThread` takes `app_scope`, a callable returning that context manager, in place of `app` and
  `serving_resources`; its thread enters it before serving and leaves it once uvicorn returns. Its server, still built
  at construction so that `stop` and `bound_address` keep it, serves a callable forwarding to the app the thread binds
  inside the scope, under `uvicorn.Config(..., interface="asgi3")`: uvicorn 0.55 loads a bound `async def` method as
  ASGI 2 otherwise, and every request would fail.
- The four readers take a `sqlite3.Connection`; `ThreadReadConnections`, `ThreadLocalConnection` and their test go,
  and so do the pool's mentions in `sqlite_sql_executor.py`'s docstring and in `vulture_whitelist.py`.
- Tests: `ReadingComposer`'s own (`tests/composition/test_reading_composer.py`, each property); `reading_app()`'s (both
  connections opened at the entry on the entering thread, both closed at its exit, an error in the body included);
  the server thread's (the scope entered and left on its thread, left after `stop`); the served webui's, a relaunched
  webui entering a second scope (an `app_scope` counting its entries); the four readers' tests give a connection; the
  app's tests build a `WebuiReads` of their doubles at their three builders.
- `ast-grep/rules/no-exit-stack-in-composition.yml`'s message, "A composition enters every resource in its run's one
  `async with`", becomes true of `reading_app()` too: a composition enters its resources in `with` and `async with`
  statements, never on an exit stack.

### Block 50, every opening a scope

- `ConnectionScope` opens at its entry and closes at its exit, through `with` and `async with` alike. The openings are
  `database(path, scripts=..., exclusive=False)`, which the tests use to reach an older version, and on it
  `catalog(path, exclusive=False)` and `local(path)`; then `reader(path)` and `in_memory()`. The bare openings
  (`open`, `open_catalog`, `open_local`, `open_reader`, `open_in_memory`) lose their public name, and `git grep` finds
  no caller of them outside the connector.
- Users in `src`: the run's `async with` (`closing_database` and its test go, the test's cases moving to the
  connector's); `reading_app()`; the console, a scope per query; the merge's checks, on `in_memory()`; the
  pre-migration copy, through `ReaderConnector`; the merge, whose opening's errors keep their translation and their
  messages by entering the scope on a `contextlib.ExitStack` inside the narrow `try` that translates them, the removal
  of a new output registered after the entry (Corrected: the stack closed in the `finally`, then a new output removed,
  since a callback registered after the entry runs before the close), so that, as today, an output whose opening
  failed is left in place.
- Tests: the scopes' own (closed at the exit however the block ends, through `with` and `async with`); the tests'
  helpers (`tests/support/adapters/driven/persistence_sqlite/`) return scopes, and each test module that opened a
  connection and closed it itself enters a scope instead, the connector's own tests included. That part is mechanical,
  every hunk an opening turned into a `with`: about 1 100 of the block's lines, in 54 test modules, 53 of which close
  a connection themselves today.
- `.claude/rules/persistence.md`: the connector opens every connection as a scope.

### Block 60, closing

- The holistic review's findings, `BACKLOG.md` reconciled, the handoff.

## Appendix B. Acceptance, in detail

- **No nested function, no private class** in the composition, after the lot, both commands print nothing; today the
  first prints `arm_when_requested` and `build_webui_thread`, the second `_Observability`:

```bash
uv run ast-grep scan --inline-rules '{id: nested-function, language: python, severity: error, message: nested, rule: {kind: function_definition, inside: {kind: function_definition, stopBy: end}}}' packages/crawler/src/p2pwatch/composition
grep -nE '^class _' packages/crawler/src/p2pwatch/composition/*.py
```

- **Only the connector closes a connection**: after the lot, the command prints lines of the connector's modules
  alone; today it prints the merge's copier (2), the pre-migration copier, the console's executor, the per-thread pool
  and the composition:

```bash
git grep -nE 'connection\.close\(\)|closing\(' -- packages/crawler/src
```

- **The run's module**: `grep -nE '^(async def|def|class) ' packages/crawler/src/p2pwatch/composition/crawler_composition.py`
  prints `_print_progress` and `CrawlerComposition` alone; today it prints twelve definitions.
- **The works' function gone**: `git grep -n 'supervised_works(' -- packages/crawler/src` prints nothing; today it
  prints its definition and the run's call.
- **Each piece built in one place**: a review item, no command seeing a composer that builds one piece in two
  properties; the holistic review checks it against appendix A's lists.
- **No piece of ours replaced, built or turned by hand by the composers' tests** (D6): `git grep -nE
  'FakeEventDispatch|build_node_health|NotificationOutbox\(|Supervisor\(|\.leave\(|\.run_once\(' --
  packages/crawler/tests/composition packages/crawler/tests/support/composition` prints nothing; today it prints 28 lines:
  the spies, the outboxes filled, the supervisors built and the turns taken by hand. The grep sees these names alone: a
  piece reached under another name is a review item of the holistic review.
- **The reading thread's connections**: `reading_app()`'s own tests (block 40); the server thread's test that the scope is entered and left on the
  server's thread.
- **What must not change**: the wiring, clean stop and stop grace tests of `tests/composition/`, the served webui's
  relaunch tests (`test_served_webui.py`), the merge's, the console's and the migrations' tests pass; their
  assertions neither changed nor removed, `git diff main` on them showing construction and import changes, and a test
  added only where a block names one.

## Appendix C. Facts

Measured at `5f1553d2`, from `packages/crawler/src/p2pwatch/composition/` unless stated.

| Fact | Command | Result |
|---|---|---|
| Parameters of `supervised_works` | `sed -n 67,97p supervised_works.py \| grep -cE '^    [a-z_]+: '` | 28 |
| Webui handlers reading off the loop | `grep -n run_in_threadpool packages/crawler/src/p2pwatch/adapters/driving/webui/app.py` | the console's two, lines 1245 and 1278 |
| Modules naming the pool | `grep -rl ThreadReadConnections packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite` | 6: the 4 readers, the pool, the console's executor (a docstring) |
| Test modules opening a connection through a helper of `tests/support/adapters/driven/persistence_sqlite/` | from `packages/crawler`: `grep -rlE 'tests\.support\.adapters\.driven\.persistence_sqlite' tests --include='*.py' \| xargs grep -lE 'open_catalog\|open_local\|open_reader\|open_catalog_at\|database_opener' \| grep -v '^tests/support' \| grep -v conftest \| wc -l` | 54 |
| Of them, closing a connection themselves | the same, then `\| xargs grep -lE '\.close\(\)\|closing\('` | 53 |
| Tests fail on an unclosed connection | `grep -n ResourceWarning packages/pytest_settings/src/pytest_settings/__init__.py` | `error::ResourceWarning` |
| Test modules using the pool | `grep -rl ThreadReadConnections packages/crawler/tests` | 5 |
| Test modules using the works' builder | `grep -rl build_supervised_works packages/crawler/tests` | 3, and the builder |
| Pieces of ours replaced, built or turned by hand by the composition's tests | `git grep -nE 'FakeEventDispatch\|build_node_health\|NotificationOutbox\(\|Supervisor\(\|\.leave\(\|\.run_once\(' -- packages/crawler/tests/composition packages/crawler/tests/support/composition \| wc -l` | 28 |
| A cached property read first by two threads at once | the spec review's probe (`.reviews/composition-wiring-spec.md`), CPython 3.13.6 | 2 objects built |

Lot 5's reads off the event loop: D14 of `agents/specs/2026-11-04-v5-release-readiness.md`, and its note "a reader
connection per worker thread, since `open_reader` serves the thread that opens it" (section "Lot 5" of its review
findings).
