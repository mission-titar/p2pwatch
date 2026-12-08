# Handoff: no function or class defined inside another (tier Spec)

Drafted by block 60's teammate from the block reports (#911, #912, #914, #915, #916, the collapsed "Block report" of
each pull request body), its own and the lead's notes, completed by block 70's from #917's report and its own,
corrected by the closing block's (80) with the holistic review (`.reviews/no-nested-definitions-holistic.md`). Spec: `agents/specs/2026-12-08-no-nested-definitions.md`,
decisions D1 to D6, shipping `BACKLOG.md`'s "No nested function" (Technical improvements), entered by
`agents/specs/2026-12-07-composition-composers-and-connection-scopes.md` section 6. It replaces that entry's
`functools.partial` as a nested function's replacement (D4). The lot's base is `main` at `74b4b35c`.

## Current state

- **No function or class is defined inside a function, and no class inside a class** (blocks 10 to 60), and the gate
  refuses one (D1, block 70): the ast-grep rule `no-nested-definition`, `severity: error`, run alone (appendix B's
  command), prints 141 matches in 47 files at `74b4b35c` (29 in `src`, the spec's count) and 0 at block 70's tip; an
  `ast` walk of every tracked Python file outside `agents/reference/` agrees (0, block 60). The dated scripts under
  `agents/reference/` keep 2 (`compare.py`, `kill_test.py`), outside the scan's globs.
- **The webui's pages are the async methods of `WebuiPages`** (D2, block 10), built by constructor injection with the
  webui's dependencies; `build_app` keeps its signature, builds the templates and the pages, then routes each path to a
  bound method in the same order. The nav's context processor is the callable dataclass `_NavContext`; the interval
  selector's link builder a module function.
- **Every callback written with `def` is a callable dataclass, a method or a module function** (D3, blocks 10 to 40,
  60, 80): a `@dataclass(frozen=True, kw_only=True)` carrying what it reads, its `__call__` checked against the
  Protocol or library signature its receiver expects; a value it reassigns (a flag, a count) an attribute of a
  non-frozen one, never a one-element list, block 80 converting the last two (F2). One plain class with no field,
  `_ReleaseWatchedFunction`, `partial(int)`'s replacement, whose identity is what `weakref.finalize` watches (F13).
  Production (block 20): `_KeyRefusal`, `_Beat`, `_MigrationsProgress`, `_ReclaimProgress`,
  `_CopyProgress`, `_ComparisonProgress`, `_QueryBudget`, `_Recorded`, `_TickingUntilEnded`, `_PlaceholderReplacer`;
  module functions `_fired`, `_fold_stored`, `_dump_traceback_to_stderr_later`.
- **No object reads another class's private member, and the gate refuses one** (block 75, the operator's rule and
  decision of 2026-12-08): its owner hands it what it needs (F1), and ruff's `SLF001` is selected. The 25 older reads
  in the tests became public reads: `FakeAmuleApi`'s routes a table of its own bound methods, with `default_answer`
  for an override falling back to the route; `FakeTime.wall_now` and `monotonic_now`; the engine's construction
  test through the error a pattern no target fills raises (block 80), the golden corpus through the targets file; the fake server's `serve_http`; `observation_read`'s
  `SELECT_OBSERVATIONS_BETWEEN` and `SELECT_BEST_OBSERVATION`; the log format checked by formatting a record. One
  `# noqa: SLF001` stays, `test_glibc_memory_releaser.py`'s cast to `ctypes._NamedFuncPointer`, the one type typeshed
  gives `CDLL.__getitem__`.
- **No `functools.partial` is left, and the gate refuses one** (D4): 10 calls at the base, 0 from block 30's tip
  (`git grep -n "partial(" -- 'packages/*.py'` prints only a test named `..._is_partial`); ruff's `banned-api` refuses
  `functools.partial` and `functools.partialmethod` (block 70), "Write a callable object carrying its values: no type
  checker sees a partial missing an argument."
- **The four fake HTTP servers' handlers are module-level classes** (block 40): a `ThreadingHTTPServer` subclass
  holding the fake, a handler reading it from `self.server`, annotated with that subclass; the fake hands its server
  what the handlers read of its private members, `released` and amuleapi's `login` and `preferences` routes (block
  75). `test_fake_files.py` leaves out a class whose name starts with `_`, a double being what other test modules
  import.
- **33 tests of a timing on the virtual loop are the coroutine they ran** (D6, block 50): marked `virtual_time` and
  `asyncio`, run on a `VirtualLoop` by the `pytest_asyncio_loop_factories` hook, which lives in
  `tests/support/virtual_time.py` (a plugin through the conftest's `pytest_plugins`); they read their loop with
  `running_virtual_loop()`, which raises in a test without the mark. A marked test requesting the `virtual_loop`
  fixture stops the run at its collection. The floor `pytest-asyncio>=1.4`.
- **The tests' other coroutines are module coroutine functions taking their values as parameters** (D6, block 60): the
  20 run in a child process, by `asyncio.run`, as a task, gathered by a helper or through the keyword search's
  harness. The login scenario's crawl is the callable dataclass `_Crawling`, since `_run` takes a callable with no
  argument; the wiring test's stalled logout the callable dataclass `_StalledLogout`; the POSIX process's second
  signal inside a statement the non-frozen `_SignalTwiceTheSecondInsideAStatement`, which keeps the statement's count,
  the coroutine ending by `SystemExit` (block 80).

## Accepted limits

The spec's section 6 (the operator's choices, 2026-12-08):

- A `# ast-grep-ignore: no-nested-definition` comment silences the rule on its line, as for any ast-grep rule; the diff
  shows it.
- Two ways run a test on the virtual loop: the 33 coroutine tests (D6), and the tests whose harness builds its objects
  on the loop, then steps it with `run_until_complete` (`test_keyword_search.py`'s `_Searches` among them, its one
  coroutine moved to module level by block 60 and still run through the harness). Converting the harnesses is debt in
  `BACKLOG.md`.
- A lambda reads values of the code around it as a nested function does: 182 lambdas stay (D1), 68 of them reading an
  enclosing value.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #911 | `refactor/webui-pages-methods` | the webui's pages as methods of one object; the spec and the harness tests' backlog entry | 187, 4 (200, 4) |
| 20 | #912 | `refactor/production-callbacks-as-objects` | the production code's callbacks as objects, its partial gone | 317, 11 (300, 10) |
| 30 | #914 | `refactor/test-callbacks-as-objects` | the tests' callbacks and partials as objects; past both bounds, approved on its row | 953, 28 (950, 28) |
| 40 | #915 | `refactor/fake-server-handlers` | the fake HTTP servers' handlers at module level | 247, 5 (240, 4) |
| 50 | #916 | `test/virtual-time-coroutine-tests` | 33 tests as coroutines on the virtual loop | 440, 6 (360, 5) |
| 60 | #917 | `refactor/test-coroutines-at-module-level` | the tests' other coroutines at module level; this draft | 333, 8 (300, 8) |
| 70 | #918 | `chore/no-nested-definition-rule` | the rule, the ban on `functools.partial`, the backlog entry deleted; this draft completed | 60, 4 (55, 4) |
| 75 | #920 | `chore/no-private-member-access-rule` | the fakes hand their servers their private members (F1), ruff's `SLF001` and the 25 older reads it finds; cut from block 80 past the 20-file bound | 128, 19 (none, cut at Act) |
| 80 | #919 | `docs/no-nested-definitions-wrap` | closing block: the holistic findings but F1, the construction test block 75's teammate found, `BACKLOG.md` reconciled, this handoff | 39, 6 (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot at block 60's tip: 60 files, +1 833 / -1 149 outside `agents/`
  (`git diff --shortstat main...HEAD -- . ':!agents'`, 2026-12-08); at block 70's tip, 63 files, +1 890 / -1 153.
- **Nested definitions left at each block's tip** (the inline rule, or an `ast` walk standing in for it): 141 in 47
  files at the base; 125 in 46 (10); 112 in 37, none in `src` (20); 59 (30); 44 (40); 21 in 8 files (50); 0 (60).
- **Departures, per block** (each as its report states it):
  - **10**: the `ContextProcessor` Protocol deleted, its one reader `_make_nav_context`'s return type, vulture refusing
    it unread ("unused class 'ContextProcessor' (60% confidence)"); Starlette's `context_processors` type now checks
    `_NavContext.__call__` (appendix A, block 10, says "still a `ContextProcessor`": to mark). The callable dataclass
    named `_NavContext`, after the function it replaces. `app.py`'s module docstring and `_catalog_entry_displays`'
    docstring named the closures, updated too.
  - **20**: `_Beat` holds the loop, the beat's period and the timer's bound method `_push_back` (the beat's body, moved
    to a method of `FaulthandlerExitTimer`), not the timer, which would have it call another object's private method;
    a `_PushBack` callback Protocol; the handle a `field(init=False)` set by the first call (appendix A, block 20, says
    "with the loop and the timer": to mark). `tach.toml`: `threading_ticker` depends on `p2pwatch.domain`, for
    `MonotonicInstant` (the 11th file).
  - **30**: four more callbacks kept a counter or a flag in a container beyond the two the spec names (`once`,
    `stale_twice` in `test_amule_api_client.py`, two progress handlers in `test_sqlite_pre_migration_copier.py`), each
    an attribute of a non-frozen dataclass; two assertions read `stale.count` and `tick.ticked`, the counts unchanged.
    `partial(int)` became `_ReleaseWatchedFunction`, a plain class with no field whose `__call__` is `...`: it carries
    no value, and no statement calls it. Choices within the spec: three identical `refuse` one module function;
    `refusing()` keeps its signature; `_StopAfterTheLastRound` takes `between_rounds` when built.
  - **40**: `test_fake_files.py`'s `_doubles_by_file` leaves out a class whose name starts with `_` (the servers and
    handlers counted as doubles otherwise; a fifth file). The operator approved it (2026-12-08). The handlers read the
    fake's private members (`_released`, `_login`, `_preferences`) as the nested classes did, within the same module,
    until block 75 (F1).
  - **50**: the hook lives in `tests/support/virtual_time.py`, not `tests/conftest.py` (appendix A, block 50: to mark):
    in the conftest it imported `VirtualLoop` before `pytest_plugins` registered the module, and pytest warned
    `PytestAssertRewriteWarning`; the conftest gains `"pytester"`. Three new tests in
    `tests/support/test_virtual_time.py` (crawler ids 3229 to 3232; section 4 and appendix B's "same test ids": to
    mark).
    `test_an_exit_after_a_delay_sets_the_timer_to_it`, a sync test running no coroutine, still requests `virtual_loop`
    (appendix B's "request no `virtual_loop`" holds for the 33: to mark). Two assertion texts lose a one-element list
    (`failed_at == _BUDGET`, `set(stored_while_waiting)`). `_api()` reads `running_virtual_loop()` itself.
  - **60**: three assertion lines follow a renamed coroutine (`" in _holding_once_requested\n"`,
    `" in _holding_once_signalled\n"`, `" in _freezing_the_loop\n"`), where appendix A, block 60, counts "two
    assertions" and calls it "the one assertion text the lot changes", which blocks 30 and 50 also change (to mark).
    The search pacing's `_searching_for_an_hour` reads the running loop with `asyncio.get_running_loop()` rather than
    taking it as a parameter, the same loop `_search_for` read. Names: `_holding_once_requested`,
    `_holding_once_signalled`, `_Crawling`, `_raising_under_a_hanging_close`,
    `_holding_a_thread_of_asyncio_s_executor`, `_holding_a_thread_of_another_pool`, `_hanging_two_closes`,
    `_hanging_the_body_and_its_close`, `_hanging_one_close_of_three`, `_ending_in_time` (shutdown bound);
    `_freezing_the_loop`, `_turning_the_loop`, `_freezing_the_loop_once_disarmed` (exit timer); `_signal_twice`,
    `_signal_twice_the_second_inside_a_statement` (POSIX process); `_searching_for_an_hour`,
    `_ticking_for_a_hundred_searches`, `_request_the_shutdown`, `_serve_then_stop`, `_stop_during_the_logout` and
    `_StalledLogout`.
  - **70**: none. Choices within the spec: the rule's tests hold the spec's cases and two more, a decorated method
    (valid) and a `def` inside an `async def` (invalid); the task's help says "nested definitions"; the rule's message
    names the replacements (D3, D6) and its note the reason, offering no exception comment.
  - **80**: `_TickOncePartlyWritten.written_bytes` is an `int` at 0 until the handler sees bytes, so the test's
    `0 < written_bytes` keeps the check the unpacking made, with no new assertion. `test_posix_process.py`'s coroutine
    takes D3's form, as `_Crawling` did, so no exemption is needed. `_signal_twice`'s `steps` stays a list: the steps
    the coroutine reached, a collection it adds to. The rule's message adds "marked virtual_time if it ran on the
    virtual loop" (F4). `test_engine_resolves_each_target_once_at_construction`, which block 75 had read through
    `MatchingEngine.target`, shows the construction again through a public behaviour: an engine built over a pattern
    no target fills, a config built without its validation, raises `InterpolationError`, and builds with no target.
  - **75**: cut from block 80 by the lead, past the 20-file bound (24 files). Each fake HTTP server's `__init__` takes
    `released`, amuleapi's also `login` and `preferences` typed by the file's `Route` Protocol, the fake handing its
    own (F1). The class 2 question the operator's rule raised, 25 older reads of a private member in the tests, which
    `SLF001` finds: fixed there and the rule selected, the operator's answer ("Reco ok", 2026-12-08); `FakeAmuleApi`'s
    `RouteOverride` Protocol is now `Route`, typing its routes too, and its unbound `RouteHandler` is gone.

## The holistic review's findings, and their exits

`.reviews/no-nested-definitions-holistic.md` (gitignored), over `origin/main...origin/chore/no-nested-definition-rule`
at `a7c697d5`: 0 CRITICAL, 0 MAJOR, 19 MINOR, each fixed, F1 in block 75 and the others in block 80, but F18. The
last row is a finding of block 75's teammate.

| # | Finding | Exit |
|---|---|---|
| F1 | Blocks 20 and 40 contradict each other on reading another class's private member: `_Beat` takes the timer's bound `_push_back` through a `_PushBack` Protocol, while block 40's handlers read their fake's `_released`, `_login`, `_preferences` | fixed in block 75 by the operator's choice, "never access another class's private member" (2026-12-08): block 20's rule kept, each fake hands its server `released`, amuleapi's also its `login` and `preferences` routes; D3's mark states the rule |
| F2 | Two one-element lists left against D3: `_TickOncePartlyWritten.written`, `test_posix_process.py`'s `counts` | fixed: `_TickOncePartlyWritten` not frozen, `written_bytes: int = 0`; the coroutine the non-frozen `_SignalTwiceTheSecondInsideAStatement`, `count: int \| None = None`, its `__call__` the coroutine, which ends by `SystemExit` and so cannot return the count |
| F3 | The draft's "For the closing block" list missed F13 to F17 | fixed: every mark made, the list giving way to this table |
| F4 | Nothing told a contributor refused a nested coroutine to mark the test `virtual_time`; the `virtual_loop` fixture's docstring still offered `run_until_complete` | fixed: the fixture's docstring names it a harness's loop and points a coroutine test at the mark and `running_virtual_loop()`; the rule's message names the mark |
| F5 | The `virtual_time` marker's description pointed at `tests/conftest.py` | fixed: `tests/support/virtual_time.py` |
| F6 | Spec: `_NavContext` "still a `ContextProcessor`", the Protocol deleted | fixed: spec mark, appendix A block 10 |
| F7 | Spec: appendix B's pathspec `'packages/*/tests'` matches nothing | fixed: spec mark, `'packages/*/tests/*'` |
| F8 | Spec: `_Beat` holds "the loop and the timer" | fixed: spec mark, appendix A block 20, the timer's private method never called from `_Beat` |
| F9 | Spec: the hook "in `tests/conftest.py`" | fixed: spec mark, appendix A block 50 |
| F10 | Spec: "the same test ids", "each test file keeps its number of assertions" | fixed: spec marks, section 4 and appendix B (3229 to 3232, a 623rd file) |
| F11 | Spec: the two files "request no `virtual_loop`" | fixed: spec mark, appendix B, the 33 request none, one sync test does |
| F12 | Spec: "two assertions", "the one assertion text the lot changes" | fixed: spec mark, appendix A block 60, block 80's `signalling.count == 10000` included |
| F13 | Spec: every callable object a frozen dataclass, the 9 partials "callable dataclasses" | fixed: spec marks, D3's detail and block 30, `_ReleaseWatchedFunction` the one plain class |
| F14 | Spec: "the two that reassign a value today", six did | fixed: spec mark, appendix A block 30 |
| F15 | Spec: block 40's `test_fake_files.py` unnamed | fixed: spec marks, section 4 and appendix A block 40, as the operator's decision of 2026-12-08 |
| F16 | Spec: "module coroutine functions taking their values as parameters", `_searching_for_an_hour` reading the loop itself | fixed: spec mark, appendix A block 60, with block 80's `_SignalTwiceTheSecondInsideAStatement` |
| F17 | Spec: block 10's two docstrings, block 20's `tach.toml` entry, block 50's `tests_without_unit` entry and `"pytester"` unaccounted for | fixed: spec marks in appendix A's blocks 10, 20, 50 |
| F18 | Block 60's pull request carries the handoff draft, which the workflow gives to block 70 | accepted, recorded in the lot's counts: moving the commit would cost a cascaded rebase of blocks 70 and 80 |
| F19 | The draft's stale lines: the current state's callbacks, a broken line, row 70's number, the runs | fixed in this handoff |
| 75's | `test_engine_resolves_each_target_once_at_construction`, read through `engine.target(...) is _TARGET_62A` by block 75, would pass against an engine resolving its targets lazily | fixed in block 80: a pattern no target fills makes the constructor raise `InterpolationError`, and the same config builds with no target; against an engine made lazy, the test fails `DID NOT RAISE` |

## The tests watched failing

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | none, no new behaviour | the 245 webui tests green; a probe listing the 15 routes of `main`'s `app.py` and the branch's: same paths, methods and order, the route names alone changing (`handle_health` to `health`), which nothing reads |
| 20 | none, no new behaviour | the ten modules' 1 487 tests green with `-W error` |
| 30 | none, no new behaviour | `test_compose_smoke.py` (its 7 partials) run in Docker, `-m compose_integration`: 21 passed in 328 s |
| 40 | none, no new behaviour | |
| 50 | the hook handing every test asyncio's loop (`E assert False` / `isinstance(<_UnixSelectorEventLoop ...>, VirtualLoop)`); `running_virtual_loop()` unchecked (`E Failed: DID NOT RAISE RuntimeError`); a marked test requesting `virtual_loop` (pytester, `assert {'passed': 2,...rors': 0, ...} == {'passed': 0,...rors': 1, ...}`) | each against a stub |
| 60 | none, no new behaviour | the three renamed stack assertions pass only if the child's dump prints the new name |
| 70 | `ast-grep/tests/no-nested-definition-test.yml` before the rule: `Error: 1 test case(s) matched no rule.`, not an assertion; then against a stub rule matching nothing, `FAIL no-nested-definition  ....MMMMMMM`; each arm's need, a rule refusing anything inside a class (`.NN........`, the two methods) and one without the class-in-class arm (`..........M`) | the rule then `PASS no-nested-definition  ...........`; `ruff check` on a scratch file importing and calling `functools.partial` and naming `partialmethod`: `All checks passed!` before the ban, 3 `TID251` after; `ast-grep scan` on a scratch nested `def`: `error[no-nested-definition]`, exit 1 |
| 75 | `ruff check .` with `SLF001` selected, before the fixes: `Found 25 errors.` | with the fakes' servers, amule's 235, amule_bump's 82 and the crawler's fakes and command line 136 green; after `SLF001`, the 770 touched tests green and `All checks passed!` |
| 80 | the construction test against the engine made lazy, its targets resolved at each read: `Failed: DID NOT RAISE InterpolationError` (the mutation reverted) | the 68 tests of the two files and of `tests/support` green |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A contributor defines a function or a class inside a function, or a class inside a class | `no-nested-definition` and its test, run by `code-pattern-check` (block 70) |
| A contributor calls `functools.partial` | ruff's `banned-api`, TID251 (block 70) |
| A contributor passes a lambda | the rule's valid case, a lambda in a function (block 70) |
| A reader looks for what a callback written with `def` or `class` reads | the rule's count, 0 at block 70's tip (2026-12-08) |
| A reader opens a webui page | `WebuiPages` (block 10) |
| A reader opens a test of a timing on the virtual loop that only awaits | the 33 `virtual_time` marks, an `ast` count over the two files (block 50); `run_until_complete` in neither |

## What must not change

| Check | Result |
|---|---|
| Each package collects the same test ids, the integration markers included (`-m ''`) | crawler 3229 at the base, 3229 at each of blocks 10 to 40's tips, 3232 at 50's and 60's, the 3 new ids of `tests/support/test_virtual_time.py` the only difference; amule 235 (30, 40), amule_bump 82 (40), each `diff` empty; block 70 touches no package (`git diff --stat` empty), and at its tip amule 235, amule_bump 82, coverage_checks 71, crawler 3232, pytest_settings 4, template_checks 64, vex_checks 131, the last four untouched by the lot; block 80's crawler 3232, amule 235, amule_bump 82, each `diff` against block 70's tip empty |
| Each test file keeps its number of assertions | appendix B's `ast` count at `74b4b35c`, read through `git show`, and at block 60's tip, then block 70's, then block 80's, block 75's included: identical for all 622 files, `tests/support/test_virtual_time.py` new with 2 (2026-12-08) |
| Every webui route, page and header | block 10's route probe; the webui's tests unchanged |
| The config's refusals, the progress lines, the console's budget, the watchdog's beats | blocks 10 and 20 change no test's code but `test_app.py`'s docstring (`git diff -U0 <parent>...HEAD -- 'packages/*/tests/*'`) |

## The lot's counts

- **Fix-backs**: none; block 75's teammate's finding on its own commit is fixed forward in block 80. **Cascaded
  rebases**: one, the split, block 80 rebased by the lead onto the inserted block 75. **Runs re-triggered**: two, on
  #919: the split's push (`48163514120`, a duplicate `48163513474` cancelled) and block 80's last push, carrying the
  construction test's fix and these documents; block 10's first `gh run watch` ended on a GitHub 502, the run itself
  green, and nothing was run again. Two re-triggered runs against nine blocks.
- **Runs**, one `pull_request` run per pull request, each green at its first try, `build-and-verify` on amd64 and arm64
  included (`gh run list --branch <head>`, 2026-12-08): #911 `48098944126`, #912 `48101000085`, #914 `48105500962`,
  #915 `48107553914`, #916 `48110605070`, #917 `48113421918`, #918 `48115509806`, #919 `48160090901` at its first
  push; #920's and #919's later runs started when this was written.
- **A step out of its block** (F18): block 60's pull request (#917, `69182d03`) carries the handoff's draft, which the
  workflow gives to the last block before the closing one, block 70, who completed it (`a7c697d5`); #917's body says
  so. Left where it is.
- **Friction**: block 30's teammate went idle waiting on its Docker run and needed the lead's message to resume, the
  case of the backlog's "No wait left unarmed in a session"; the common brief now asks for the foreground wait. The
  lead told the operator the closing block would stay under the bounds when recommending the class 2 fix; it took
  the block to 24 files, hence the split into block 75.
- No body called unreadable so far.

## Pitfalls learned

- **Appendix B's pathspec `'packages/*/tests'` matches nothing** (10): `git diff -- 'packages/*/tests'` prints nothing
  whatever the tests' diff; `'packages/*/tests/*'` does (marked in the spec).
- **vulture refuses a Protocol left unread** (10): a callback Protocol whose only reader was the replaced function's
  return type goes with it.
- **A frozen dataclass holding a dict is unhashable** (20): `_KeyRefusal`, which nothing hashes.
- **`lru_cache` over a callable dataclass copies its fields onto the memo** (20), through `update_wrapper`; nothing
  reads them.
- **`tests/contracts`, `tests/support` and `tests/fakes` are inside the coverage measure** (30): a callback moved there
  must have every line run.
- **`@asynccontextmanager` on `__call__` makes a callable object a Starlette lifespan** (30): a bare async generator
  takes Starlette's deprecated path.
- **A module-level class of `tests/fakes` counts as a double** for `test_fake_files.py` unless private (40).
- **Python 3.13 evaluates annotations at definition** (40): a server class annotated with its fake sits after it,
  so that no annotation needs quoting; block 60's module coroutines sit after the private classes they annotate with
  (`_Searches`, `_Threads`).
- **pytest-asyncio's loop factories hook, once implemented, is called for every asyncio test** (50): `None` is a
  `UsageError`, so an unmarked test gets `{"default": asyncio.new_event_loop}`; a single factory adds nothing to the
  ids. It receives `metafunc.definition`, hence `item: pytest.Function`; it sees async tests only.
- **A conftest importing one of its own `pytest_plugins` before registering it** (50) makes pytest warn
  `PytestAssertRewriteWarning: Module already imported so cannot be rewritten`.
- **A pytester run of the hook** (50) loads it with `-p tests.support.virtual_time` and declares the marker in its own
  ini, else `pytest_settings`' unknown-mark error fails the collection too.
- **A child's stack dump prints a coroutine by its name** (60): moved to module level, a private coroutine's name
  carries its underscore, and the assertion reading it follows.
- **`ast-grep test` with a test file and no rule of its id fails as a missing rule** (70): `matched no rule`, no
  verdict; a stub rule matching nothing gives the red step on the cases.
- **A teammate idle "waiting for the Docker run" was not woken when it ended** (30): the common brief now asks a
  long command in the foreground, or its exit line awaited in the foreground.
- **ruff's `SLF001` reads the string type of a `cast`** (75): `cast("ctypes._NamedFuncPointer", ...)` is refused, the
  same name in a return annotation is not.
- **`logging.Formatter` has no public read of its format** (75): a test formats a record with it and compares the line,
  `formatTime` giving the date.
- **`ast-grep test` run bare reports every invalid case `Wrong`, "No ... baseline found"** (80): the repository keeps
  no snapshots, and the gate runs it with `--skip-snapshot-tests`.

## Not validated

- **The Docker integration suites**: block 30 ran `test_compose_smoke.py` locally (21 passed). Block 40 touched no
  module an integration suite imports; block 50's hook runs for every asyncio test, the async integration tests of
  `test_amuled_api.py`, `test_amuled_download.py` and `test_crawler_loop.py` included; block 60's files carry no
  integration marker and no integration suite imports them. None ran locally from block 40 on; continuous integration
  runs them on each pull request. No test file of blocks 75 and 80 carries an integration marker.
- **A node running the lot**: the deployed node stays stopped until v5; no behaviour changes.

## `BACKLOG.md`

Block 10 added the Debt entry "The tests stepping the virtual loop through a harness become coroutines". Block 70
deleted "No nested function". Block 80 reconciled the file against the spec's section 6: no other change, each
adjacent item keeping its text, and no finding exits to the backlog.

## Next step

The operator reads the stack and merges it with `gh stack merge --rebase`, the lead first rebasing it onto `main` if
it moved. The lot changes what the image ships without changing its behaviour; a release is the operator's decision,
v5 planned after lots 5 to 7. The backlog's next lot is v5's lot 5, the webui, which starts from `WebuiPages`.
