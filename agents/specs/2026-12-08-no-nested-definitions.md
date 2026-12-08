# No function or class defined inside another

Tier Spec, settled with the operator in its Discuss on 2026-12-08; the operator chose every decision below. It ships
the backlog's "No nested function" (Technical improvements), entered by
`agents/specs/2026-12-07-composition-composers-and-connection-scopes.md` section 6. The facts are measured at
`74b4b35c` (appendix C).

## 1. In short

The tree defines 137 functions and 4 classes inside a function, 29 of the functions in production code, in 47 files.
A nested definition hides the values it reads, and cannot be named, typed or tested alone: the operator calls it a
smell never to write. This lot turns each one into a module function, a method or a callable object carrying its
values, turns the tests that only run a coroutine into that coroutine, bans `functools.partial`, then has the gate
refuse any nested definition.

## 2. What the operator will see

Nothing: the same crawl, webui, config refusals, log lines and exit codes. A contributor sees the gate refuse a
nested definition and a `functools.partial`. (Corrected: and a read of another class's private member, block 75.)

## 3. Decisions

- **D1. The gate refuses every function or class defined inside a function, and every class defined inside a class;
  a lambda stays allowed.** *A nested function hides what it reads, every class then sits at a module's top level, and
  the gate cannot tell a lambda reading values from a sort key.* Block 70.
- **D2. The webui's pages become the methods of one object built with the webui's dependencies, to which the app
  routes each path.** *Constructor injection (Seemann), the form of every adapter: the dependencies are typed once.*
  Block 10.
- **D3. A callback that reads values of the code handing it over becomes a callable object carrying them; one that
  reads only its object's state, a method; one that reads nothing, a module function.** *The type checker then checks
  the callback's signature against the one its receiver expects.* Blocks 10 to 40, 60. (Corrected: and no object
  reads another class's private member, the operator's rule of 2026-12-08: what one needs, its owner hands it, as the
  exit timer hands its beat a bound method and each fake its HTTP server what the handlers read. Blocks 20, 40, 75.
  ruff's `SLF001` refuses one in the gate, the operator's decision of 2026-12-08: block 75 gives the 25 older reads of
  the tests a public read, and a `# noqa: SLF001` with its reason where typeshed names a private class alone.)
- **D4. `functools.partial` is banned.** *Neither mypy nor pyrefly sees a partial missing an argument, so a callback
  built by one is checked only when a test calls it.* Blocks 20, 30, 70.
- **D5. The `Ticker` port keeps its callback.** *The thread running a long SQLite operation is blocked in it and cannot
  report its own progress; without the callback, each caller would hold the thread, the clock and the wait the port
  keeps out of it.* No block.
- **D6. A test that only runs a coroutine on the virtual loop becomes that coroutine, which pytest-asyncio runs on the
  virtual loop; any other coroutine a test defines becomes a module coroutine function.** *The test then reads top to
  bottom; a coroutine run in a child process, by `asyncio.run`, as a task or through a harness built on the loop has
  no test body to become.* Blocks 50, 60.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks that hold them: appendix B.

### The gate

- **A contributor defines a function or a class inside a function, or a class inside a class.** The gate fails,
  naming the rule. *Today: 141 such definitions pass.*
- **A contributor calls `functools.partial`.** The gate fails. *Today: 10 calls pass.*
- **A contributor passes a lambda.** The gate passes, as today.

### Reading the code

- **A reader looks for what a callback written with `def` or `class` reads.** Its fields, typed, or its object's
  attributes. *Today: 56 callbacks read values of the function that defines them.*
- **A reader opens a webui page.** It is a method of the pages' object, its dependencies the object's attributes.
  *Today: a closure inside the function that builds the app.*
- **A reader opens a test of a timing on the virtual loop that only awaits.** The test is the coroutine.
  *Today: 33 tests run a coroutine that they or a helper of their module define, then check what it did.*

### What must not change

- Every behaviour the tests check: each package collects the same test ids, and each test file keeps its number of
  assertions. (Corrected: the crawler collects 3232 ids where it collected 3229, the 3 of the new
  `tests/support/test_virtual_time.py` the only difference, a 623rd test file holding 2 assertions; and
  `tests/test_fake_files.py` no longer counts a class of `tests/fakes` whose name starts with `_` as a double, block
  40, the operator's decision of 2026-12-08.)
- Every webui route, page and header.
- The config's refusals and their messages.
- The progress lines of the migrations and of the pre-migration copy, the console's time budget, the loop watchdog's
  beats.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/webui-pages-methods` | the webui's pages as methods of one object; the spec and a backlog entry in its first commit | 200 lines, 4 files |
| 20 | `refactor/production-callbacks-as-objects` | the production code's nested functions and its partial | 300 lines, 10 files |
| 30 | `refactor/test-callbacks-as-objects` | the tests' callbacks and partials; past both bounds, one operation | 950 lines, 28 files |
| 40 | `refactor/fake-server-handlers` | the fake HTTP servers' handlers at module level | 240 lines, 4 files |
| 50 | `test/virtual-time-coroutine-tests` | 33 tests as coroutines on the virtual loop | 360 lines, 5 files |
| 60 | `refactor/test-coroutines-at-module-level` | the tests' other coroutines at module level | 300 lines, 8 files |
| 70 | `chore/no-nested-definition-rule` | the rule, the ban on `functools.partial`, the backlog entry deleted | 55 lines, 4 files |
| 75 | `chore/no-private-member-access-rule` | the fakes hand their servers their private members (F1), ruff's `SLF001` and the 25 older reads it finds (Corrected: cut from block 80, past the 20-file bound) | measured: 128 lines, 19 files |
| 80 | `docs/no-nested-definitions-wrap` | closing block | 40 lines, 3 files |

One stack from `main`, one block per operation. Block 30 passes both bounds of `agents/workflow.md`: a cut of one
conversion reads no easier, as the operator held for the previous lot (2026-12-07), and its row asks his approval of
the bounds. The rule and the ban come last, once nothing in the tree breaks them. The estimates are a Sonnet agent's,
from the files each row touches at `74b4b35c`.

## 6. Limits and scope

### Accepted limits

- A `# ast-grep-ignore: no-nested-definition` comment silences the rule on its line, as for any ast-grep rule; the
  diff shows it (the operator, 2026-12-08, refusing a rule against such comments, which a trailing comment naming both
  rules would still escape).
- Two ways run a test on the virtual loop: the 33 coroutine tests (D6), and the tests whose harness builds its objects
  on the loop, then steps it with `run_until_complete`. Converting the harnesses is another operation; the operator
  put it in the backlog as debt (2026-12-08).
- A lambda reads values of the code around it as a nested function does: 182 lambdas stay (D1), 68 of them reading an
  enclosing value.

### Decisions replaced

- `BACKLOG.md`'s "No nested function" names `functools.partial` among a nested function's replacements: a callable
  object takes its place (D4).

### Adjacent backlog items

- **No nested function** (Technical improvements): this lot ships it; block 70 deletes the entry.
- **New entry, Debt**: the tests that step the virtual loop through a harness become coroutines too (the operator,
  2026-12-08); written by block 10.
- **A generic way to write the tests' stubs and spies**: block 30 makes the tests' callbacks callable objects, which
  that mechanism may later replace; it stays open, its candidates unmeasured against them.
- **Contract tests for the fakes of outside systems**: block 40 moves the fake servers' handlers, not their answers;
  the suites against the real systems remain to write.
- **A rule test naming no rule fails the gate**: the new rule's test names its rule; untouched.
- **An inventory of the coined terms**: the lot's names follow `.claude/CLAUDE.md`'s Naming and add no glossary
  entry; untouched.
- **v5 release readiness** (lots 5 to 7), **the Grype scan**, **multi network**, **sort the files view by first
  seen**, **the webui in the visitor's time zone**, **`merge` refuses a source whose schema is not the node's**,
  **mutation testing in the gate**, **test quality**, **no wait left unarmed in a session**, **adopt ty**, **drop the
  wxWidgets build**: untouched. Lot 5 rewrites webui pages, which block 10 makes methods; it starts from them.

## Appendix A. Design, block by block

### The decisions, in detail

- **D1.** The rule matches the syntax tree: a `def`, `async def` or `class` whose ancestors include a `def`, and a
  `class` whose ancestors include a `class`; a method of a module-level class passes. A function decorated inside a
  function is refused like any other. The rule's message names the replacements (D3, D6); its note offers no
  exception comment, unlike `no-dynamic-attribute`'s. A class inside a class closes over nothing, so it is refused for
  one form alone: every class at a module's top level, found and imported as any other. ruff refuses a named lambda
  (E731), so a nested function cannot become one; an inline lambda can replace a one-expression one, which nothing
  refuses (section 6).
- **D2.** Starlette 1.10.0 routes a bound method as it routes a function (appendix C). The app factory keeps its
  signature, so the reading composer and the webui's tests do not change. The routes' names, which Starlette takes
  from the endpoint's `__name__`, become the methods' names; nothing reads them (no `url_for` or `url_path_for` in the
  webui, its templates or its tests).
- **D3.** A callable object is a `@dataclass(frozen=True, kw_only=True)` (Corrected: but one, block 30's
  `_ReleaseWatchedFunction`, `partial(int)`'s replacement, a plain class with no field: its identity is what it is
  for, and a dataclass with no field compares equal to every other instance) whose `__call__` has the signature the
  receiver's Protocol or library expects, generic when the callback is (`class _Recorded[R]`). What the callback
  changes between calls lives on it: a collection it adds to is a field of the frozen dataclass (a spy's records); a
  value it reassigns (a flag, a count, an event it replaces) is an attribute of a dataclass that is not frozen, which
  its caller reads afterwards, never a one-element list. A value known only at each call builds the object at each
  call. A signature a library imposes keeps the `# noqa: PLR0917` its nested form carries (SQLite's authorizer takes
  5 positional arguments). pydantic's validators, SQLite's handlers and functions, and `re.sub` accept callable
  objects (appendix C).
- **D4.** ruff's `banned-api` (TID251), which already bans `Callable`, bans `functools.partial` and
  `functools.partialmethod`, the second for the same reason though the tree has none.
- **D6.** pytest-asyncio's `pytest_asyncio_loop_factories` hook, added in 1.4.0 (the lock pins 1.5.0), gives a test
  marked `virtual_time` a `VirtualLoop` and every other one the default loop; the test ids do not change, over the
  whole crawler suite (appendix C). It declares `item` alone, pluggy passing a hook the arguments it names. A test
  marked `virtual_time` reads its loop with `running_virtual_loop()`, never the `virtual_loop` fixture, which would
  build a second loop.

### Names

- `WebuiPages`, in `adapters/driving/webui/app.py`: the webui's pages (D2), each method named after its page
  (`health`, `metrics`, `dashboard`, `files`, `file`, `sources`, `source_name`, `source`, `target`, `node`, `restart`,
  `console`, `console_run`, `console_csv`).
- `no-nested-definition`: the ast-grep rule (D1), `ast-grep/rules/no-nested-definition.yml`.
- `virtual_time`: the marker (D6); `running_virtual_loop()`, in `tests/support/virtual_time.py`, the running loop as a
  `VirtualLoop`, raising when the test lacks the marker.
- Each callable object, server class and module coroutine is named after what it does, by `.claude/CLAUDE.md`'s
  Naming, private to its module unless another module imports it.

### Block 10, the webui's pages

- `WebuiPages(*, templates, segment_by_id, reads, console_query_runner, node_metric_lister, health_describer,
  shutdown_requester)`, its 14 pages async methods whose bodies keep their lines, the closed-over names read from
  `self`.
- The class takes the place of `build_app`'s head in the module, the pages staying where they are, and `build_app`
  follows it: git then shows the pages' bodies unchanged (about 200 changed lines instead of 950).
- `build_app` builds the templates and the pages, then routes each path to its bound method, in today's order.
- `_make_nav_context(amule_url)` becomes a callable dataclass holding `amule_url`, still a `ContextProcessor`.
  (Corrected: `_NavContext`; the `ContextProcessor` Protocol, whose one reader was `_make_nav_context`'s return type,
  is deleted, vulture refusing it unread, and Starlette's `context_processors` type checks `_NavContext.__call__`.)
- `_interval_selector`'s `url` becomes a module function taking `path` and `kept_params`.
- The docstrings naming `handle_target` (`displays.py`, `tests/adapters/driving/webui/test_app.py`) name
  `WebuiPages.target`. (Corrected: `app.py`'s module docstring and `_catalog_entry_displays`' docstring, which
  named the closures, too.)
- `BACKLOG.md`, Debt: the tests stepping the virtual loop through a harness become coroutines, linking this spec's
  section 6.
- Tests: no test's code changes; the webui's tests pass.

### Block 20, the production code

- `config/validation_problems.py`: both `refuse` become one callable dataclass holding the error's type, message and
  context, given to `AfterValidator`.
- `faulthandler_exit_timer.py`: `beat` becomes a callable dataclass, not frozen, built at each entry of
  `exit_if_the_loop_freezes` with the loop and the timer, rescheduling itself through `loop.call_later` and keeping
  the next beat's handle, which the context manager cancels at its exit. (Corrected: `_Beat` holds the loop, the
  beat's period and `push_back`, the timer's bound method `_push_back` typed by a `_PushBack` Protocol, not the
  timer, whose private method it would then call (D3); the handle is a `field(init=False)` its first call sets.)
- `persistence_sqlite/sqlite_database_connector.py`, both `report_running`, and `sqlite_pre_migration_copier.py`,
  `report_written` and `report_elapsed`: callable dataclasses, the `Ticker`'s `Tick` (D5).
- `persistence_sqlite/sqlite_sql_executor.py`: `_progress` becomes a callable dataclass, not frozen, holding the clock,
  the start, the budget and whether it aborted, given to `set_progress_handler`; the executor reads the flag from it
  in place of today's one-element list.
- `persistence_sqlite/variants.py`: `recorded` becomes a generic callable dataclass holding the function, its name and
  the failures; `fold_stored`, which reads nothing, a module function.
- `threading_ticker.py`: `tick_until_ended` becomes a callable dataclass, the ticking thread's target. (Corrected:
  `tach.toml` gives `threading_ticker` `p2pwatch.domain`, for the `MonotonicInstant` the dataclass holds.)
- `domain/matching/engine.py`'s `fired` and `domain/matching/interpolation.py`'s `replace`: a module function taking
  the candidates, and a callable dataclass holding the target given to `re.sub`.
- `composition/process_composer.py`: the partial over `faulthandler.dump_traceback_later` becomes a module function,
  since the file descriptor it binds is a module constant.
- Tests: no test's code changes; the tests of these modules pass.

### Block 30, the tests' callbacks

- Every nested function of the tests that blocks 40 to 60 leave: a callable dataclass, a method or a module function
  (D3), including the two that reassign a value today (`test_amule_api_client.py`'s `round_trip` at line 244,
  `test_sqlite_source_point_store.py`'s `count`). (Corrected: six reassigned one: also `test_amule_api_client.py`'s
  `once` and `stale_twice`, and two progress handlers of `test_sqlite_pre_migration_copier.py`, now `_StaleOnce`,
  `_StaleTwice`, `_TickOnceBeforeTheFile` and `_TickOnce`.)
- The 9 partials of the tests: callable dataclasses. (Corrected: `partial(int)` became a plain class, as D3's detail
  states.) The one in
  `tests/support/adapters/driven/persistence_sqlite/sqlite_database_connector.py`, `partial(int)`, becomes a callable
  object built anew at each registration, never `int`: its identity is what `weakref.finalize` watches to see SQLite
  release the function at the connection's close.
- `tests/integration/test_compose_smoke.py`'s run needs Docker (`-m compose_integration`): the teammate runs the
  tests it changes there.

### Block 40, the fake HTTP servers

- `FakeAmuleApiServer`, `FakeGluetunControlServer`, `FakeGithubServer`, `FakeHealthEndpointServer`: a module-level
  `ThreadingHTTPServer` subclass holding the fake, `__init__(self, server_address, *, fake)` (Corrected: and what the
  handler reads of the fake's private members, handed by the fake, block 75: `released`, and amuleapi's `login` and
  `preferences` routes; D3), and a module-level
  handler class reading it from `self.server`, which it annotates with that subclass: the standard library's idiom,
  with no factory and no new `# noqa`. (Corrected: and `tests/test_fake_files.py`, whose inventory of doubles now
  leaves out a class whose name starts with `_`, the servers and handlers counting as doubles otherwise: the
  operator's decision, 2026-12-08.)

### Block 50, the virtual-time tests

- `tests/conftest.py`: the `pytest_asyncio_loop_factories` hook (D6), which refuses a test marked `virtual_time` that
  requests the `virtual_loop` fixture. `pyproject.toml`: the `virtual_time` marker, the floor `pytest-asyncio>=1.4`.
  (Corrected: the hook lives in `tests/support/virtual_time.py`, a plugin through the conftest's `pytest_plugins`, to
  which the conftest adds only `"pytester"`: imported by the conftest before the plugin registered, `VirtualLoop` made
  pytest warn `PytestAssertRewriteWarning`. `pyproject.toml` also gains the `tests_without_unit` entry of the new
  `tests/support/test_virtual_time.py`.)
- `tests/support/virtual_time.py`: `running_virtual_loop()`.
- The 33 tests, marked `virtual_time` and `asyncio`, their loop `running_virtual_loop()`: in
  `test_amule_api_client_search_pacing.py`, 13 that define a coroutine and 11 that run one through
  `_starts_of_a_client_built_over` (5) or `_hour_of_three_keywords` (6), helpers that become coroutines the tests
  await; in `test_faulthandler_exit_timer.py`, 9 that define one. A test's body is its coroutine's.

### Block 60, the tests' other coroutines

- The 20 other coroutines (`test_crawler_composition_shutdown_bound.py`'s 10, the 3 of
  `test_faulthandler_exit_timer.py` run in a child process, `test_posix_process.py`'s 2, the search pacing's
  `_search_for`'s `task`, and one each in `test_crawler_composition_wiring.py`, `test_keyword_search.py`,
  `test_catalog_reevaluator.py`, `test_served_webui.py`): module coroutine functions taking their values as
  parameters. (Corrected: the search pacing's `_searching_for_an_hour` reads the running loop with
  `asyncio.get_running_loop()`, the loop `_search_for`'s closure read, rather than taking it; and block 80 makes
  `test_posix_process.py`'s `_signal_twice_the_second_inside_a_statement` a callable dataclass, not frozen, whose
  `__call__` is the coroutine, the statement's count an attribute in place of a one-element list, since the coroutine
  ends by `SystemExit` and cannot return it.) `test_crawler_composition_wiring.py`'s `stalled_logout`, the transport
  callback its coroutine uses, moves with it.
- `test_crawler_composition_shutdown_bound.py`'s `_run` takes a callable with no argument: a coroutine that reads
  values (`crawling`) reaches it as a callable dataclass whose `__call__` is that coroutine.
- Names that repeat (two `holding`, three `in_time`, two `hanging`) become distinct at module level. The child's
  stack dump prints the coroutine's name, which two assertions read (`" in holding\n"`, `" in frozen\n"`): a renamed
  coroutine's assertion follows its new name, the one assertion text the lot changes. (Corrected: three assertions
  read a coroutine's name, now `_holding_once_requested`, `_holding_once_signalled` and `_freezing_the_loop`; blocks
  30, 50 and 80 change assertion texts too, each test file keeping its count: `stale.count`, `tick.ticked`,
  `failed_at == _BUDGET`, `set(stored_while_waiting)`, `signalling.count == 10000`.)

### Block 70, the rule

- `ast-grep/rules/no-nested-definition.yml` (D1), `severity: error`, and its test: invalid, a `def` and an
  `async def` in a `def`, a `def` in a method, a decorated `def` in a `def`, a `class` in a `def`, a `class` in a
  `class`; valid, a module function, a method, a lambda in a function.
- The root `pyproject.toml`: the two `banned-api` entries (D4), their message "Write a callable object carrying its
  values: no type checker sees a partial missing an argument."; `code-pattern-check`'s help names the nested
  definitions.
- `BACKLOG.md`: "No nested function" deleted.

### Block 80, closing

- The holistic review's findings, `BACKLOG.md` reconciled, the handoff.

## Appendix B. Acceptance, in detail

- **No nested definition**: after block 70, `uv run poe code-pattern-check` passes, and `uv run ast-grep scan` on a
  scratch file holding a nested `def` exits 1 naming `no-nested-definition`; today the rule, run alone, prints 141
  matches in 47 files:

```bash
uv run ast-grep scan --globs '!agents/reference/**' -r ast-grep/rules/no-nested-definition.yml --json=compact . \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d), len({m["file"] for m in d}))'
```

- **No partial**: after block 70, `uv run ruff check` on a file holding `from functools import partial` prints
  `TID251`; today it prints no `TID251`.
- **The same test ids**: in each package, the collected ids before the lot and at the top of the stack are the same
  set, the integration markers included (Corrected: but the crawler's 3 new ids of
  `tests/support/test_virtual_time.py`, 3229 then 3232):

```bash
( cd packages/<pkg> && uv run pytest --collect-only -q -m '' --no-cov | grep '::' | sort ) > ids-<pkg>-<rev>.txt
```

- **The same assertions**: in each test file, the number of `assert` statements and of `pytest.raises` calls before
  the lot and at the top of the stack are equal, a moved callback's assertions staying in its module (Corrected: over
  622 files, the new `tests/support/test_virtual_time.py` holding 2):

```bash
git ls-files 'packages/*/tests/*.py' | xargs python3 -c 'import ast,sys
for p in sys.argv[1:]:
    t = ast.parse(open(p).read())
    print(p, sum(isinstance(n, ast.Assert) or (isinstance(n, ast.Attribute) and n.attr == "raises") for n in ast.walk(t)))'
```

- **The production blocks**: blocks 10 and 20 change no test's code, the docstring in `test_app.py` aside:
  `git diff -U0 <parent>...HEAD -- 'packages/*/tests'` shows that docstring's lines alone. (Corrected: the pathspec
  is `'packages/*/tests/*'`; `'packages/*/tests'` matches nothing, whatever the tests' diff.)
- **The 33 coroutine tests**: after block 50, `test_amule_api_client_search_pacing.py` and
  `test_faulthandler_exit_timer.py` call `run_until_complete` nowhere and request no `virtual_loop` (Corrected: the 33
  request none; `test_faulthandler_exit_timer.py`'s sync test `test_an_exit_after_a_delay_sets_the_timer_to_it`, which
  runs no coroutine, still does); an `ast` count of
  the `virtual_time` marks in them gives 33. A marked test that requests `virtual_loop` stops the run at its collection.
- **The gate**: `uv run poe check` ends with `GATE GREEN` at every block's tip.

## Appendix C. Facts

Measured at `74b4b35c`, on 2026-12-08. The spec's review reran each probe under
`/tmp/claude-1000/s/019849362826/scratchpad/review/`.

| Fact | Evidence |
|---|---|
| 137 functions and 4 classes defined inside a function, in 47 files; the 4 classes, the fake servers' handlers, are inside a class too; no other class is inside a class | the rule of block 70, run alone (appendix B): `141 47`; an `ast` walk of `git ls-files '*.py'` |
| 29 of the functions in production code (10 files, 16 in the webui's app), 108 in the tests (37 files) | the same scan, split on `/src/` |
| 56 callbacks reading values of their enclosing function, 9 reading none, 4 helpers called on the spot, the 14 pages, 43 coroutines, the fake servers' 11 methods | an `ast` walk of each match: its uses and the enclosing names it reads |
| 33 tests run a coroutine on the virtual loop and nothing else: 22 define it (13 search pacing, 9 faulthandler), 11 reach it through two helpers of the search pacing's module | the review's `d6.py` |
| 182 lambdas, 39 in production code, 68 reading an enclosing value | `ast-grep scan --inline-rules` on kind `lambda`; the review's `lambdas_frees.py` |
| 10 `functools.partial` calls: 1 in production code (the composition), 9 in the tests (7 in `test_compose_smoke.py`); no `partialmethod` | `grep -rn "partial(" --include=*.py packages` |
| `partial(int)` lets `weakref.finalize` fire at the connection's close, `int` never; a callable object built anew does | the review's `finalize_probe.py`, `finalize_object_probe.py` |
| A partial missing an argument passes mypy 2.4.1 (`--strict`) and pyrefly 1.5.0 as a callback Protocol's value; mypy sees a bound argument's wrong type, pyrefly only a wrong name | a probe passing `partial(report)`, `partial(report, path=3)` and `partial(report, pth="a")` where a `Tick`-like Protocol is expected |
| Starlette 1.10.0 treats a bound method or a partial as a request-response endpoint | `starlette/routing.py`, `Route.__init__`: `inspect.isfunction(...) or inspect.ismethod(...)`, partials unwrapped |
| pytest-asyncio 1.5.0's hook runs a marked test on `VirtualLoop` (an hour of virtual sleep in under a second), the others on the default loop, a sync test's `virtual_loop` fixture unaffected; over the whole crawler suite, the 3229 ids unchanged and the suite green; the hook appeared in 1.4.0 | a probe project with the hook and the repository's `virtual_time.py`, `-W error`; the review's `vt/`; pytest-asyncio's changelog |
| pydantic's `AfterValidator` takes a callable object, its error type, message and context kept | the lead's and the review's probes |
| `sqlite3`'s `create_function`, `set_authorizer` and `set_progress_handler` take callable dataclasses, a non-frozen one carrying the abort flag | the review's `sqlite_probe.py` |
| A `ThreadingHTTPServer` subclass holding the fake serves a real request to a handler annotating `server` with it, clean under mypy `--strict` and pyrefly | a probe serving `GET /x` |
| ruff's `banned-api` on `functools.partial` flags the `from functools import partial` import and `functools.partial(...)` | `ruff check --isolated --select TID251` on a probe |
| ast-grep 0.51.3 honours `# ast-grep-ignore: <rule-id>` for any rule; a rule refusing such comments misses a trailing one that names it too | the review's `sgprobe/`; a probe of two rules over three comments |
