# The crawler's composition read top to bottom

Tier Spec, a lot inserted before lot 5 of `agents/specs/2026-11-04-v5-release-readiness.md`, settled with the operator
in its Discuss on 2026-12-05. The facts are measured at `e19f75a8` (appendix C).

## 1. In short

Followed from `__main__.py`, the crawler cannot be read. Its start and its stop are spread over several functions, three
of which push their closes onto one shared stack, its steady state lives in the lifecycle, and the list of what it runs
is assembled by seven functions in four modules. This lot rewrites the composition so that one function reads as the program's life:
every resource opened in one `async with`, in its order, and closed by that statement in the reverse order; and one
function builds every work the supervisor runs, each by its own class. On the way it fixes a latent defect the Discuss
measured: the shutdown's close bound cuts only the close in progress, so a stop can still hang. A last-resort exit
replaces it.

## 2. What the operator will see

- Nothing new on a normal run or stop: the same lines on stderr, exit 0, but the first line of a stop by a signal
  (`docker compose stop`, Ctrl-C), which no longer says the searches in flight finish, since the stop cancels them (Corrected: the line reworded in Act, the
  operator's choice, 2026-12-06).
- A stop held by a close that blocks the process now ends 5 s after the shutdown deadline, every thread's stack on
  stderr, exit code 1; Docker starts the node again when the stop came from the webui's restart button. Today such a
  stop waits until Docker kills the container, or for ever after a restart from the webui.
- A stop whose deadline runs out before the closes, a notification service slow to answer, and whose logout then
  hangs, amuled not answering, ends the same way. Today the logout is cut 5 s later and the node exits 0; the databases
  are now closed by the process's exit, as after a Docker kill.

## 3. Decisions

The operator chose D1 to D4 and D7 in the Discuss; D5 and D6 follow from them.

- **D1. The crawl's run is one function: its resources opened in one `async with`, in their order, and closed by it in
  the reverse order; what depends on them is built and run in its body.** *The program's life then reads top to bottom
  in one place, its close order carried by the syntax instead of a stack that helpers fill.* Block 30.
- **D2. Each resource is its own context manager: the aMule client by its own `__aenter__` and `__aexit__`, which
  replace its public `open` and `close`, the databases through `_closing`, an `asynccontextmanager` of the composition
  (Corrected: was `contextlib.closing`, which an `async with` refuses; appendix C); a call on a client never entered
  is a bug, and after its exit the client is closed, as today.** *A close is then tied to its open by the language, and
  no call reaches amuled outside the statement.* Blocks 10, 30.
- **D3. A last-resort exit, armed once the supervisor sees the shutdown request, for the shutdown deadline plus 5 s,
  writes every thread's stack and exits the process, whatever holds it.** *Today's bound cuts only the close in
  progress and never a synchronous one, and a stop requested from the webui has no Docker kill behind it.* Block 20.
- **D4. One function builds every work the supervisor runs, each by its own class, in the order the supervisor starts
  them.** *What the crawler does then reads at a glance, and a click leads to each work's code.* Blocks 50 to 80.
- **D5. The run function is the only one that enters a resource; the composition's other functions build objects.**
  *No helper can then hide a step of the start or of the stop.* Blocks 30 to 80.
- **D6. One adapter owns `faulthandler`'s timer for both exits, the frozen loop's and the last resort's.** *`faulthandler`
  keeps one timer per process, so two owners would override each other.* Block 20.
- **D7. Tests on the assembled Docker stack stop the node, by Docker and by the webui's restart, amuled answering or
  frozen, and check it exits 0 within its budget, before any kill.** *The budget holds only if every close fits in
  it, which only the assembled stack runs together.* Block 40.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today, which
each block's test watches first. The tests and commands that hold them: appendix B.

### Reading the composition

- **A reader opens the crawl's run.** Every resource the crawler holds is entered in one `async with` of that function,
  in its order, and no other function enters one. *Today: four closes pushed onto one shared stack by three functions.*
- **A reader looks for what the crawler runs.** One function builds every work, each by its class, in the order they
  start. *Today: seven functions in four modules.*
- **Code calls the aMule client outside its `async with`.** The type check refuses `open` and `close`, and any other
  call on a client never entered fails as a bug. *Today: `open` and `close` are public, and a call on a client never
  opened logs in.*

### The stop

- **A close blocks the process after the shutdown is requested.** The process exits 1, 5 s after the deadline, every
  thread's stack on stderr. *Today: it waits for that close, without end.*
- **A second close hangs after the deadline cut the first.** The same. *Today: the second runs to its end, unbounded.*
- **The deadline runs out before the closes, then the logout hangs.** The same. *Today: the logout is cut 5 s later,
  exit 0.*
- **A stop whose closes end in time.** The last resort is cancelled and the process runs on to its normal exit.
  *Today: there is no last resort.*

### The stop on the Docker stack

These hold on `main` too: the tests guard them from now on.

- **`docker compose stop` on the node.** It exits 0 before its deadline. *Today: the same, untested.*
- **The same, `ed2k` frozen.** The deadline cuts the logout, "Shutdown deadline elapsed", exit 0 within the deadline
  plus 5 s. *Today: the same, untested.*
- **The webui's restart.** The node exits 0 before its deadline. *Today: the same, untested.*

### What must not change

- The crawl as the wiring tests drive it: they pass, unchanged.
- The order the resources open and close in.
- The lines a clean stop writes on stderr, and its exit 0, its first line reworded aside (Corrected: block 25).
- A deadline cutting a logout amuled never answers: the databases still close, "Shutdown deadline elapsed", exit 0.
- The loop watchdog's exit on a frozen loop.
- Docker's stop grace at least the longest deadline the config accepts plus the 5 s.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/amule-client-context-manager` | the aMule client a context manager (the spec in its first commit) | 300 lines, 14 files |
| 20 | `fix/shutdown-last-resort-exit` | the last-resort exit, armed once the supervisor sees the shutdown request | 400 lines, 9 files |
| 25 | `test/clean-stop-writes-its-lines` | a clean stop's three lines on stderr, guarded before block 30 rewrites the stop, and its first line reworded | 90 lines, 5 files |
| 30 | `refactor/crawl-in-one-async-with` | the crawl's resources in one `async with`, the shared stack removed | 340 lines, 6 files |
| 40 | `test/stop-within-its-budget` | the node stopped on the Docker stack | 120 lines, 2 files |
| 50 | `refactor/keyword-searches-in-client-works` | the searches built with the client's other works | 200 lines, 4 files |
| 60 | `refactor/supervised-works-function` | the status reading, the searches and the stall watch in one function | 450 lines, 6 files |
| 70 | `refactor/download-works-in-supervised-works` | the download and source tracking in it too | 250 lines, 4 files |
| 80 | `refactor/every-work-in-supervised-works` | the webui's watch and the notifier's works in it too | 350 lines, 8 files |
| 90 | `docs/composition-top-down-wrap` | closing block | 50 lines, 4 files |

One stack from `main`. The client becomes a context manager (10) and the last resort takes over the stack's close bound
(20) and a test guards the clean stop's lines (25) before the stack goes (30), so no block leaves a stop less bounded
than `main` and the rewrite is proven to keep those lines; the Docker stack then proves the
stop's budget (40) on the shape every later block keeps. The works gather in one function in four steps (50 to 80), on
the composition 30 leaves. Block 20 assumes git pairs its two renamed modules (a rename is paired by content, at 50 %
alike at least); if it does not, the rename goes first as its own block, flagged mechanical. The estimates are a Sonnet
agent's, from the files each row touches at `e19f75a8`, its 500 lines for the client's works split here into 60 and 70;
each block is measured after committing. (Corrected: block 25 inserted in Act, block 30 measuring 545 lines and 8
files with the clean stop's test, 483 and 7 without it; row 25 is that test's measured 62 lines, the fake's fix,
about 2, its test, about 16, and the line's rewording, about 7 lines in `posix_process.py` and its test.)

## 6. Limits and scope

### Accepted limits

- The last resort arms once the supervisor runs: a signal during the start leaves the start's tail unbounded, as today
  (the webui's start, the login up to its 60 s bound, the node's id, the reevaluation's stop). A start that fails closes
  what it had opened without it: the logout under the client's own bounds (10 s a phase, 60 s a request) where today's
  close bound cut it at 5 s, the webui's join under its 5 s, the databases' synchronous close. A close's failure then
  chains onto the first error instead of being suppressed.
- The last resort covers the statement alone: once it has closed, `asyncio`'s teardown still waits, as today, up to
  300 s for an executor thread, such as a send apprise left running.
- The last resort's exit reads like a crash, exit 1 and the stacks: they tell the operator where the stop hung. The
  databases are then closed by the process's exit, as after Docker's kill or the loop watchdog's exit today.
- At the longest deadline the config accepts (25 s), its 5 s reach Docker's 30 s grace: Docker's kill may come first,
  without the stacks. The shipped deadline (10 s) leaves 15 s.
- On a node's first start, the dashboard's identifier is blank until the client's login returns: the node's id is read
  once every resource is open.
- A forced stop (a second signal) during the databases' opening loses the line "Shutdown requested during the start",
  `PosixProcess`'s exit now coming first; "Forced shutdown." still shows, and SQLite has rolled the migrations back
  either way.
- In the in-process tests, a stop that outlasts its deadline plus 5 s ends pytest with exit 1; the stacks show only
  under `-s`, pytest capturing stderr otherwise.
- The command line still reaches the composition through the `CrawlerRunner` port, whose one implementation it is (D7
  of `agents/specs/2026-10-18-hexagonal-architecture.md`).

### Decisions replaced

- D63 of `agents/specs/2026-12-04-v5-lot-4d-health-model-simplified.md`, the composition in named steps each receiving
  what the previous one built: the `async with` now carries the order.
- In `agents/specs/2026-11-09-v5-fault-isolation.md`, the bounded shutdown's "the close after the deadline is bounded,
  exit 0 is kept for a requested shutdown": a close after a fired deadline is now bounded by the last resort, which
  exits 1 (the operator, 2026-12-05).
- D10 of the hexagonal spec keeps its rule and its reconnection, the composition opening and closing the client and no
  port declaring it; a call now reaches amuled only between the client's entry and its exit.

### Adjacent backlog items

- **Lot 5, the webui**: comes after this lot and builds its off-loop reads on the composition it leaves.
- **Multi network, stage 5**: a second client adds a loop over the clients to D4's function, each client adapter its
  own context manager under D2.
- **Lot 7, the migration guide and the docs**: its operator pages tell the last resort's exit, which no page outside
  `docs/contributing/` describes today.
- **Lot 6**, **test quality**, **mutation testing in the gate**, **a generic way to write the tests' stubs and
  spies**, **contract tests for the fakes of outside systems**, **no wait left unarmed in a session**: untouched.
  Block 25's fix to the amuleapi fake concerns a request its client abandoned, which no port promise states, so it
  needs no contract run against amuled (Corrected: added with block 25).

## Appendix A. Design, block by block

### Names

- `supervised_works`, in `composition/supervised_works.py`: D4's function, named after what it returns.
- `FaulthandlerExitTimer`: `FaulthandlerLoopWatchdog` renamed (D6), after the system and the one timer it owns; it
  implements `LoopWatchdog` and offers the composition the last resort.
- The glossary: `loop watchdog` keeps its meaning, its class renamed; `last-resort exit` names the other arming of
  `faulthandler`'s timer, which `FaulthandlerExitTimer` owns.

### Block 10, the aMule client a context manager

- `open`'s body becomes `AmuleApiClient.__aenter__`'s, which returns the client; `close`'s becomes `__aexit__`'s, so a
  call to `open` or `close` no longer type-checks. Their behaviour is kept: amuled down and a refused password tolerated
  at the entry, a logout after any login in flight at the exit, a second exit sending nothing.
- `_connect`, through which every port method opens a missing session (D10's reconnection), refuses a client never
  entered with an error that is no `ExpectedError`, so the supervisor counts it as a bug; after the exit it raises
  `ApiUnreachableError` as it does today once closed. Between the two, the reconnection is unchanged.
- The composition enters the client on today's stack in place of its `open` and its pushed `close`; block 30 moves it
  into the `async with`.
- Tests: a pytest fixture enters each client a test asks for by its `async with` and exits it at the test's end; the
  bodies of the adapter's tests keep their shape and lose their trailing `close`. The tests whose subject is the close,
  a second one or one racing a request, enter the client with an `async with` of their own. The contract's, the fake
  server's, `test_keyword_search.py`'s, `test_amule_client_works.py`'s and the integration suites' clients, some never
  opened today, go through the same fixture or an `async with`. A test calls a client never entered and sees the bug's
  error.
- The entry marks the client entered before its login, whatever the login's outcome, so a client entered while amuled
  was down still logs in at its first call: `test_a_call_after_a_tolerated_unreachable_open_logs_in_and_succeeds`,
  converted to the entry, guards that path.
- **Why**: D2. The open and the close are each called from one source site today, but every port method logs in when
  no session is open (appendix C): refusing a client never entered is what makes the statement the only way in. The
  fixture: the operator's choice in the Discuss, a test's subject being the adapter's behaviour rather than how it is
  entered, at 260 lines where an `async with` in every test re-indents 750 over two blocks; many tests leave their client open
  today, and the fixture closes them all.

### Block 20, the last-resort exit

- `FaulthandlerLoopWatchdog` is renamed `FaulthandlerExitTimer`, from its class with Serena. It gains `exit_after(delay)`,
  which sets `faulthandler`'s timer once for `delay`, after which its beats no longer set it again and its loop
  context's exit no longer cancels it; and `cancel()`.
- `shutdown_bound` takes the exit timer and a `close_margin_seconds`, which the composition passes as
  `CLOSE_TIMEOUT_SECONDS`: arming it reschedules its deadline as today and calls `exit_after(deadline + margin)`; its
  exit cancels the timer in a `finally`, on every way out, a `ShutdownDeadlineError` included, once everything inside
  it has closed.
- Tests: the adapter's unit tests over its spies (the final arming, the beats that no longer reset it, the context exit
  that leaves it, the cancel). In-process tests of `shutdown_bound` over a spy exit timer read its arming and its
  cancel on every way out, `ShutdownDeadlineError` included: they hold its coverage, which pytest-cov does not measure
  in a subprocess. Subprocess tests of `shutdown_bound` with a small margin, the closes as contexts nested inside it:
  armed, then a body holding the main thread synchronously, exit 1 after the deadline plus the margin with the stack
  on stderr; armed, then a nested exit hanging after the deadline cut it, the same; armed, the deadline running out in
  the body, then a nested exit hanging, the same; armed, the deadline cutting a nested exit and the others closing in
  time, `ShutdownDeadlineError` and exit 0 past the margin; armed, then a body ending in time, exit 0 past the margin.
  The first three are red on `main`'s `shutdown_bound`, which never exits; the last two against a stub that arms and
  never cancels.
- Docs: `docs/contributing/architecture.md` §10.1's row of the frozen loop and §13's paragraph name the renamed timer,
  and a row of §10.1 tells the last resort; §12's table, `tach.toml`, `vulture_whitelist.py` and the glossary follow the
  rename.
- **Why**: D3, D6. `faulthandler`'s timer runs on a thread of its own, so it cuts a close holding the main thread, even
  one holding the GIL; a second arming replaces the first (appendix C). 5 s is what Docker's 30 s grace leaves past the
  longest deadline the config accepts. The margin is a parameter so the subprocess tests do not wait 5 s.

### Block 25, the clean stop's lines guarded

- A test runs the assembled crawler against the amuleapi fake, raises `SIGTERM` once the supervisor has read the status,
  and reads on stderr "Workers stopped.", "amuled session closing…" and "Databases closed: exiting.", in that order,
  then the run's end.
- Its assertion holds on the tree already, so it is checked red once against a mutation, two of the lines swapped
  (`At index 0 diff: 'amuled session closing…' != 'Workers stopped.'`), named in the block's report; with
  `PYTHONDONTWRITEBYTECODE=1`, since a swap keeps the module's size and a stale `.pyc` can survive the restore.
- `FakeAmuleApiServer._serve_http` returns on an `http.disconnect`, a request its client abandoned before its body;
  its test in `test_fake_amule_api_server.py` drives the server's ASGI callable with a `receive` answering
  `http.disconnect` on a `POST` and reads no request and no failure, red before the fix (a raw socket closed early does
  not discriminate, uvicorn not having read the request when the server exits). The fix stays in the server, not in
  `FakeAmuleApi`, where tolerating an empty body would hide a client sending one. The shutdown cancels a search in flight, whose `POST` the fake otherwise handled with an empty body,
  failing on it and re-raising at its exit: the clean stop's test failed 12 runs in 20 on block 20's tree, 6 in 20 on
  block 30's first commit, and 20 in 20 passed with the fix (the review's measure, 2026-12-06).
- **Why**: block 30 rewrites the stop; the test lands first so the rewrite is proven to keep the lines rather than
  arriving with them, and it takes block 30 back under its bound (Corrected: block inserted in Act). A test that fails
  at random would not keep a block green alone.
- The first line of a stop, "Shutdown requested: finishing in-flight searches, clean close… (Ctrl-C again to force)",
  becomes "Shutdown requested: stopping, clean close… (Ctrl-C again to force)", in `PosixProcess` and its test.
  **Why**: the supervisor cancels every work once the shutdown is requested, the searches in flight included, so the
  line told the operator the opposite of what happens; an adjacent defect found by the review of the Act corrections,
  present on `main`, fixed here on the operator's choice (2026-12-06) since this block is about the stop's lines.

### Block 30, the crawl in one `async with`

- `run_crawler` loads the config, sets the log level and logs the version; builds the clocks, the run state, the process,
  the exit timer, the opener, the engine and the in-memory stores the webui reads; then enters
  `async with (process, shutdown_bound(...), _closing(catalog), _closing(local), serve_webui(...), amule_client)`
  (Corrected: `_closing` for `closing`, D2). Its
  body resolves the node's id, builds the observability, the works and the lifecycle, runs the lifecycle, then writes
  "Workers stopped." and "amuled session closing…"; "Databases closed: exiting." is written once the statement has
  closed everything. `OpeningInterruptedError` is caught around the statement.
- `resource_stack`, `_run_then_close`, `_open_databases`, `_Databases`, `_SupervisedWorks`, `_serve_webui` and
  `shutdown_bound`'s `close` go; `_observability` builds from the node's id and the stores.
- The statement's items open in today's order. The node's id moves after the webui and the client, neither of which
  reads it (appendix C).
- The webui's thread watch is built in the body from the statement's served webui, until block 80 moves it.
- Tests: `test_crawler_composition_resource_stack.py` deleted; `test_crawler_composition_shutdown_bound.py` loses its
  close parameter's tests; block 25's test of a clean stop and the wiring tests unchanged (Corrected: the clean
  stop's test moved to block 25). That the run's closes sit inside the bound, which block 20's nested tests rely on, is the statement's
  shape, read in review.
- An ast-grep rule refuses `ExitStack` and `AsyncExitStack` in `composition/`, with its tests.
- Docs: `docs/contributing/architecture.md`'s paragraph on `composition/` tells the one statement, the node's id read
  once the resources are open.
- **Why**: D1, D2, D5. The close order the 2026-10-24 handoff held by a comment is now the syntax's; ruff's `SIM117`,
  selected, refuses a nested `with` that could join its parent, and the rule keeps the shared stack from coming back.

### Block 40, the node stopped on the Docker stack

- Three tests in the `compose_integration` suite (`tests/integration/test_compose_smoke.py`), on the smoke stack, which
  sets no restart policy, so a core that exits stays `exited`; each times the stop of the core's service and reads its
  exit code and its log:
  - `docker compose stop` on the core, amuled answering: exit 0, "Databases closed: exiting." in its log, before its
    deadline;
  - the same once `ed2k` is frozen (`docker compose pause`), so the logout hangs: "Shutdown deadline elapsed", exit 0,
    within the deadline plus 5 s;
  - the webui's restart control, the shutdown requested inside the process: exit 0 before its deadline.
- They hold on `main` already, so each is checked red once by hand, the image rebuilt (`--build`) with a close made to
  outlast the budget and named in the block's report: for the stop and the restart, a database's close sleeping past
  the deadline plus 5 s; for the frozen `ed2k`, the webui's join sleeping as long, since the deadline already cuts an
  asynchronous logout. Each then fails on exit 1 from the last resort, or 137 from Docker's kill.
- Docs: `docs/contributing/testing.md` §3.4 lists them with the suite's other stops.
- **Why**: D7. A frozen `ed2k` is the outage the deadline exists for; the restart is the path with no Docker kill
  behind it.

### Blocks 50 to 80, every work in one function

The end state: `supervised_works(...)` builds, in the order the supervisor starts them, the webui's thread watch, the
status reading, the download and source tracking where configured, one search per channel and keyword, the stall
watch, then one notifier's work per service; each as `SupervisedWork(work=<Class>(...), time_limit=...)`. The backoff
and the file judge, which the lifecycle reads too, are built in the run's body and passed in. Each block moves its
tests with their subject.

- **Block 50**: `keyword_searches` leaves `application/steps/keyword_search.py`; the client's works build each
  `KeywordSearch` themselves. Its tests move to `test_amule_client_works.py`, `test_keyword_search.py` building its
  searches directly.
- **Block 60**: `supervised_works.py` takes the status reading, the searches and the stall watch from
  `AmuleClientWorks.over` and `works_in_start_order`, which go; the tracking still comes from `DownloadSteps`. Their
  tests become `test_supervised_works*.py`, one of them on a node that downloads; `DownloadSteps`' own tests stay in
  `test_amule_client_works.py` until block 70, which moves them too.
- **Block 70**: `DownloadSteps` dissolves into the function, the steps both tracking works share built once in it under
  the download's condition; `amule_client_works.py` goes. Docs: `docs/contributing/architecture.md` §12's table.
- **Block 80**: the webui's thread watch and the notifier's works join the function; `notification_sending.py` goes,
  its tests moving to `test_supervised_works*.py`. The webui's start and join timeouts move to `served_webui.py`, where
  the function reads them for the watch's time limit without importing `crawler_composition`. Docs:
  `docs/contributing/architecture.md` §10.3 and §12's table name the one function.
- **Why**: D4, D5.

### Block 90, closing

- The holistic review's findings, `BACKLOG.md` reconciled, the handoff.

## Appendix B. Acceptance, in detail

Each item of section 4 is held as follows, named in its block's pull request report.

- **One `async with`**: the ast-grep rule of block 30, its tests red on a `composition/` module holding an
  `AsyncExitStack`, the tree's current one included; `git grep -n -E
  'AsyncExitStack|enter_async_context|push_async_callback|stack\.callback' -- packages/crawler/src/p2pwatch/composition`
  empty after block 30, 11 lines on `main`. That no other function enters a resource is read in review.
- **One function for the works**: `git grep -n 'SupervisedWork(' -- packages/crawler/src` in `supervised_works.py`
  alone after block 80; on `main`, 7 lines in 4 modules. `test_supervised_works*.py` asserts the start order.
- **The client outside its `async with`**: block 10's test of a client never entered, red on `main`, where the call
  logs in; `open` and `close` gone from the class, read in its diff.
- **The stop**: block 20's subprocess tests, the three exits red on `main`'s `shutdown_bound`, which never exits, the
  two in-time paths red against a stub that arms and never cancels; that the run's closes sit inside the bound, the
  statement's shape, read in review.
- **The stop on the Docker stack**: block 40's three tests, `uv run pytest -m compose_integration --no-cov` in
  `packages/crawler`, green on `main` too, each checked red once by hand against a close outlasting the budget.

What must not change, and what holds it:

- The crawl: `git diff main -- packages/crawler/tests/composition/test_crawler_composition_wiring.py` empty at the top
  of the stack, its tests passing.
- The order the resources open and close in: the statement itself, read in review.
- The deadline cutting a stalled logout:
  `test_crawler_composition_wiring.py::test_the_shutdown_deadline_spares_the_run_then_cuts_a_logout_amuled_never_answers`.
- The loop watchdog: `::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack`, in the renamed module.
- Docker's grace: `test_crawler_composition_stop_grace.py`.
- The lines of a clean stop: block 25's test reading them on stderr (Corrected: block 30's before); the stop's first
  line, `test_posix_process.py`'s exact reads of stderr, its expected line changed first (Corrected: block 25); the
  deadline's line,
  `test_argparse_command_line.py`'s.

## Appendix C. Facts

Measured at `e19f75a8`, 2026-12-05. The scripts are the Discuss's, in `/tmp/claude-1000/s/834572617282/scratchpad/`
(`stack_close_after_cut.py`, `nested_close_after_timeout.py`, `parenthesized_async_with.py`,
`faulthandler_one_timer.py`), run with `uv run python -I` in `packages/crawler`.

- **The path from `__main__`** (read from the code): 12 calls to a work's turn, two of them on an abstract method,
  `CrawlerRunner.run_crawler` and `Work.run_once`.
- **The closes** (`git grep -n -E 'stack\.(callback|push_async_callback|enter_async_context)' --
  packages/crawler/src`): four, pushed from three functions, `_open_databases` (the catalog, the local database),
  `_serve_webui` and `_supervised_works` (the client).
- **The works** (`git grep -n 'SupervisedWork(' -- packages/crawler/src`): 7 lines in 5 functions, `_serve_webui`
  (`crawler_composition.py`), `AmuleClientWorks.over` and `DownloadSteps.works_over` (`amule_client_works.py`),
  `keyword_searches` (`keyword_search.py`) and `notification_sending` (`notification_sending.py`), whose lists
  `works_in_start_order` (`amule_client_works.py`) and `_supervised_works` (`crawler_composition.py`) assemble.
- **The reconnection**: every port method goes through `_call`, which opens and logs the session in when there is none
  (`amule_api_client.py`, `_call` and `_connect`), so a client never opened logs in at its first call today.
- **Today's close bound**: `resource_stack` bounded at 0.1 s over three closes of 0.3 s leaves after 0.70 s, the first
  cut, the other two closed; the same under `shutdown_bound` at 0.1 s raises `ShutdownDeadlineError` after 0.70 s.
  `AsyncExitStack` goes on with the next callbacks once one raises.
- **Nested contexts after a timeout**: three exits of 0.3 s after a 0.1 s `asyncio.timeout` end at 1.00 s; the timeout
  cancels once.
- **One `async with (...)`**: its items open in order, each reading the earlier ones' targets, and close in the reverse
  order (Python 3.13).
- **`sqlite3`**: a connection's own `with` commits and leaves it open; `contextlib.closing` closes it. (Corrected,
  measured in Act, 2026-12-06: on `2181a7de` with `closing` in place of `_closing` for both databases, `uv run mypy
  src` in `packages/crawler` reports 4 errors, `__aenter__` and `__aexit__` for each; at run time, `TypeError:
  'closing' object does not support the asynchronous context manager protocol`; `contextlib.aclosing` needs an
  `aclose`, which a connection lacks.)
- **`faulthandler`**: a second `dump_traceback_later` replaces the first (armed at 0.3 s then 5 s, alive after 1.0 s);
  its timer cuts a synchronous call on the main thread (`time.sleep(3)` under 0.3 s: exit 1 after 0.3 s,
  `Timeout (0:00:00.300000)!` on stderr), one holding the GIL too (the review's `sum(range(10**11))`: exit 1 after
  0.32 s). No pytest configuration of the repository arms it; under pytest's capture its stacks are lost (the review's
  measure).
- **The client's `open` and `close`**: one source call each (`crawler_composition.py:619-620`), no internal caller;
  `git grep -c -E '\bclient\.(open|close)\(\)' -- packages/crawler/tests` counts 69 lines in 10 modules, not all of them
  this client's.
- **What the webui and the client read**: `_webui_thread` takes the config, the in-memory stores, the shutdown
  requester, the engine, the clocks and the opener; `_amule_api_client` the config, the clocks and the search start
  store over `local.db`; neither the node's id.
- **Docker**: `stop_grace_period: 30s` and `restart: unless-stopped` (`deploy/compose.yml`); the webui's restart
  requests the shutdown inside the process.
- **The stop's lines**: no page of `docs/` quotes them.
- **tach**: `p2pwatch.composition` is one module, so a file added inside it needs no entry.
- **The wiring tests** import only `CrawlerComposition` from the composition.
