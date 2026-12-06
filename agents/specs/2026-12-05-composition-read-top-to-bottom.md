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
- The last resort's 5 s past the deadline count from the moment the stop is decided: a signal, handled at the main
  thread's next bytecode, the webui's restart, or an error ending the run; the deadline counts from the request, at
  the loop's next turn. A stop requested during a step holding the process, a run ended by an error whose closes then
  hang, and a stop whose last thread, such as a notification's send, holds the process after the closes end 5 s past
  the deadline, exit 1 and the stacks; today the first two wait for what holds them, the last until the thread ends.
  A stop during a login that outlasts the deadline, amuled trickling its answer or a deadline under what remains of the
  client's 10 s phase at the request, ends at the deadline, "Shutdown deadline elapsed", exit 0; today it waits for the login, 10 s for a silent
  amuled, up to 60 s for a trickling one, and after the webui's restart nothing else ends it. A stop during the
  migrations or the reevaluation ends as today, at their next check, exit 0. (Corrected: blocks 85 and 87, the operator's choice, 2026-12-06.)

## 3. Decisions

The operator chose D1 to D4 and D7 in the Discuss; D5 and D6 follow from them.

- **D1. The crawl's run is one function: its resources opened in one `async with`, in their order, and closed by it in
  the reverse order; what depends on them is built and run in its body.** *The program's life then reads top to bottom
  in one place, its close order carried by the syntax instead of a stack that helpers fill.* Block 30.
- **D2. Each resource is its own context manager: the aMule client by its own `__aenter__` and `__aexit__`, which
  replace its public `open` and `close`, the databases through `closing_database`, an `asynccontextmanager` of the
  composition (Corrected: was `contextlib.closing`, which an `async with` refuses, appendix C; named `_closing` until
  block 90 made it public for its test); a call on a client never entered
  is a bug, and after its exit the client is closed, as today.** *A close is then tied to its open by the language, and
  no call reaches amuled outside the statement.* Blocks 10, 30.
- **D3. A last-resort exit, armed as soon as the stop is decided, at the shutdown request or when the run ends on an
  error, for the shutdown deadline plus 5 s from then, writes every thread's stack and exits the process, whatever
  holds it; only the process's end cancels it.** *Today's bound cuts only the close in progress and never a synchronous
  one, and a stop requested from the webui has no Docker kill behind it; armed at the decision and never cancelled
  before the end, it bounds the start's stop and what follows the closes too.* Blocks 20, 85. (Corrected: was armed
  once the supervisor sees the shutdown request and cancelled once the statement has closed; block 85, the operator's choice, 2026-12-06.)
- **D8. The shutdown's deadline counts from the request too, and a signal is handled when it is received, at the main
  thread's next bytecode: one plain handler for the whole run, which requests the shutdown at the main thread's next bytecode and leaves the rest to the
  loop.** *The deadline then starts at the request, at the loop's next turn, the last resort in the handler itself; a
  stop during a login outlasting the deadline ends by the deadline with exit 0; and a signal needs no turn of a loop a
  step may hold: "it is the principle of a signal, to be handled when received" (the operator). CPython runs the
  handler at the next bytecode, so a SQLite statement delays it to its next check or its end (appendix C).* Block 87. (Corrected: added in Wrap, the operator's choice, 2026-12-06.)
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
- **A stop whose closes end in time.** The process ends normally before the last resort fires, its end cancelling it.
  *Today: there is no last resort.* (Corrected: was "the last resort is cancelled"; block 85.)
- **A signal, then a step in Python holds the process, the start's or the run's.** The process exits 1, the deadline
  plus 5 s after the signal, every thread's stack on stderr. *Today: it waits for the step, without end.* (Corrected:
  blocks 85 and 87, the operator's choice, 2026-12-06.)
- **A stop requested during a login that outlasts the deadline.** The deadline cuts the login, "Shutdown deadline
  elapsed", exit 0. *Today: it waits for the login, 10 s for a silent amuled, up to 60 s for a trickling one.*
  (Corrected: block 87, the operator's choice, 2026-12-06.)
- **The run ends on an error, then a close hangs.** The process exits 1, the deadline plus 5 s after the error.
  *Today: it waits for that close, under its own bounds or without end.* (Corrected: block 85, the operator's choice, 2026-12-06.)
- **The closes end in time, then a thread holds the process.** The process exits 1, the deadline plus 5 s after the
  request. *Today: the interpreter's exit waits for it until it ends, an apprise send included, after up to 300 s of
  `asyncio`'s teardown for a thread of its default executor.* (Corrected: block 85, the operator's choice, 2026-12-06.)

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
| 85 | `fix/last-resort-armed-at-any-stop` | the last resort armed as soon as the stop is decided, cancelled only by the process's end | 470 lines, 15 files |
| 87 | `fix/signals-handled-when-received` | one plain signal handler for the whole run, the deadline armed at the request | 420 lines, 16 files |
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
about 2, its test, about 16, and the line's rewording, about 7 lines in `posix_process.py` and its test.) (Corrected:
block 85 inserted in Wrap, from the holistic review's finding on the closes of a run ended by an error, the operator
choosing the general fix, and block 87 from the review of its correction, the operator choosing the signal handled
when received; their estimates a Sonnet agent's, from the files they touch at block 80's tip.)

## 6. Limits and scope

### Accepted limits

- A start whose opening fails, an item of the statement raising at its entry, closes what it had opened before the
  last resort is armed: the webui's join under its 5 s, the databases' synchronous close, unbounded; the client, whose
  own entry failed, has nothing to close. A close's failure then chains onto the first error instead of being
  suppressed. (Corrected: was any signal during the start and any start that fails, the logout included; blocks 85
  and 87 arm at the request and at the run's error.)
- A signal during one SQLite statement is handled when the statement reaches the opener's check, during the opening,
  or returns: the reclaim's `wal_checkpoint(TRUNCATE)`, `VACUUM`'s final rewrite of its copy onto the database
  (`VACUUM INTO` has none), and past the opening any statement of the run, no connection then having a check; the last resort and the deadline count from then. A stop requested before
  such an operation began and outlasted by it is cut at the deadline plus 5 s, exit 1, SQLite rolling its block back.
  The migrations and the reevaluation otherwise stop at their next check, exit 0. (Corrected: blocks 85 and 87, the operator's choice, 2026-12-06.)
- A stop during the start's asynchronous steps that outlast the deadline, a trickled login above all, now ends by the
  deadline, the step cut, "Shutdown deadline elapsed", exit 0, where today the step ran to its end. (Corrected: block
  87, the operator's choice, 2026-12-06.)
- The process leaves the last resort armed when the run returns, for its end to cancel; the crawler's tests, whose
  process outlives a run, cancel it at each test's teardown, in `packages/crawler/tests/conftest.py`. (Corrected:
  block 85, the operator's choice, 2026-12-06.)
- The last resort's exit reads like a crash, exit 1 and the stacks: they tell the operator where the stop hung. The
  databases are then closed by the process's exit, as after Docker's kill or the loop watchdog's exit today.
- At the longest deadline the config accepts (25 s), its 5 s reach Docker's 30 s grace: Docker's kill may come first,
  without the stacks. The shipped deadline (10 s) leaves 15 s.
- On a node's first start, the dashboard's identifier is blank until the client's login returns: the node's id is read
  once every resource is open.
- A forced stop (a second signal) during the databases' opening loses the line "Shutdown requested during the start",
  `PosixProcess`'s exit now coming first; "Forced shutdown." still shows, and SQLite has rolled the migrations back
  either way. (Corrected: block 87 schedules the forced exit on the loop, so the line shows again before the exit 1,
  as an emulation of its shape measured in pass 6 of the spec's review.)
- In the in-process tests, a stop that outlasts its deadline plus 5 s, counted from its request, ends pytest with
  exit 1; the stacks show only under `-s`, pytest capturing stderr otherwise.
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
  implements `LoopWatchdog` and `LastResortExit`.
- `LastResortExit`, a driven port, `exit_after(delay)`: what `RequestShutdown` arms at the request; `ShutdownBoundArmer`
  goes with block 87. (Corrected: block 85, the operator's choice, 2026-12-06)
- `LAST_RESORT_MARGIN_SECONDS`, the 5 s past the deadline, for `CLOSE_TIMEOUT_SECONDS`, which bounds no close since
  block 20 (the holistic review). (Corrected: block 85, the operator's choice, 2026-12-06)
- The glossary: `loop watchdog` keeps its meaning, its class renamed; `last-resort exit` names the other arming of
  `faulthandler`'s timer, which `FaulthandlerExitTimer` owns, set as soon as the stop is decided and cancelled only by
  the process's end (Corrected: block 85).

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
  context's exit no longer cancels it; and `cancel()` (removed by block 85).
- `shutdown_bound` takes the exit timer and a `close_margin_seconds`, which the composition passes as
  `CLOSE_TIMEOUT_SECONDS`: arming it reschedules its deadline as today and calls `exit_after(deadline + margin)`; its
  exit cancels the timer in a `finally`, on every way out, a `ShutdownDeadlineError` included, once everything inside
  it has closed. (Corrected: the exit timer, the margin and the `finally` removed from the bound by block 85, its
  arming by block 87.)
- Tests: the adapter's unit tests over its spies (the final arming, the beats that no longer reset it, the context exit
  that leaves it, the cancel). In-process tests of `shutdown_bound` over a spy exit timer (Corrected: block 20, over
  spies of `faulthandler`'s two callbacks under the real `FaulthandlerExitTimer`, the `no-protocol-base` rule refusing
  a structural `Protocol` in `src`; block 85 removed those spies) read its arming and its cancel on every way out, `ShutdownDeadlineError` included: they hold its coverage, which pytest-cov does not measure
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
  `async with (process, shutdown_bound(...), closing_database(catalog), closing_database(local), serve_webui(...),
  amule_client)` (Corrected: `closing_database` for `closing`, D2). Its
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
  `KeywordSearch` themselves. Its time limit test moves to a module of its own on the virtual-time loop,
  `test_amule_client_works_searches.py` (Corrected: block 50, a synchronous test warning under
  `test_amule_client_works.py`'s `asyncio` mark), `test_keyword_search.py` building its searches directly.
- **Block 60**: `supervised_works.py` takes the status reading, the searches and the stall watch from
  `AmuleClientWorks.over` and `works_in_start_order`, which go; the tracking still comes from `DownloadSteps`. Their
  tests become `test_supervised_works*.py`, one of them on a node that downloads; `DownloadSteps`' test goes to a module
  of its own, `test_amule_client_works_download_steps.py`, until block 70, which moves it too (Corrected: block 60, no
  test of `test_amule_client_works.py` being `DownloadSteps`' own).
- **Block 70**: `DownloadSteps` dissolves into the function, the steps both tracking works share built once in it under
  the download's condition; `amule_client_works.py` goes. Docs: `docs/contributing/architecture.md` §12's table.
- **Block 80**: the webui's thread watch and the notifier's works join the function; `notification_sending.py` goes,
  its tests moving to `test_supervised_works*.py`. The webui's start and join timeouts move to `served_webui.py`, where
  the function reads them for the watch's time limit without importing `crawler_composition`. Docs:
  `docs/contributing/architecture.md` §10.3 and §12's table name the one function.
- **Why**: D4, D5.

### Block 85, the last resort armed at any stop

- `RequestShutdown` takes a `LastResortExit` and the delay, the deadline plus `LAST_RESORT_MARGIN_SECONDS`: its
  `request_shutdown` arms the last resort, then sets the run state. The webui's restart and a signal's handler reach
  it, so the stop is bounded from its request; a signal's handler runs at the main thread's next bytecode before
  `PosixProcess` hands the signals to the loop, at the loop's next turn after, until block 87.
- The crawl's run arms it when its body ends, by the statement's last item, an `asynccontextmanager` of the
  composition whose exit, the statement's first, arms it on every way out of the body, before the client's logout: a
  run ended by an error is bounded from the error. An item rather than a `try` around the body, which would indent it
  again.
- `FaulthandlerExitTimer.exit_after`: the first arming wins, a later one does nothing, so the budget runs from the
  moment the stop was decided. No lock: `exit_after` keeps its exit's end on an injected `MonotonicClock`, sets its
  flag, then arms; the beat sets its timer, then reads the flag again and, if an exit was set meanwhile, sets the exit
  again with what remains of it; the loop context's exit cancels the timer, then reads the flag again and, if an exit
  was set meanwhile, sets it again the same way. A plain signal handler interrupting a beat or the context's exit then
  cannot deadlock, and any interleaving with the webui's thread ends with the exit's timer set last (a lock would rest on an order of three classes no test
  guards, pass 5 of the spec's review measured a plain handler blocked on one).
- `cancel()` and the bound's `finally` go: the process's end cancels the timer, `asyncio`'s teardown and the
  interpreter's exit included (appendix C). The holistic review's finding on `cancel()` leaving `_exit_set` set goes
  with it.
- `shutdown_bound` keeps the deadline alone, which the supervisor arms when it sees the request, as before block 20,
  until block 87.
- The crawler's tests cancel `faulthandler`'s timer at each test's teardown, by an autouse fixture in
  `packages/crawler/tests/conftest.py`: every test that runs a crawl in pytest's process, `tests/composition`'s and
  `tests/integration/test_crawler_loop.py` included, any future one too, with no convention to keep; the wiring module
  stays unchanged.
- Renames, from the holistic review: `CLOSE_TIMEOUT_SECONDS` to `LAST_RESORT_MARGIN_SECONDS`, the compose test's
  `_LAST_RESORT_MARGIN_SECONDS` reading it or matching its name, the adapter's test helper `watchdog()` to
  `exit_timer()`. `tach.toml`: the port's module, and `p2pwatch.application.use_cases`' and the timer's dependency on
  it; the timer's on `p2pwatch.application.ports.driven.monotonic_clock`, and on `p2pwatch.domain` if it names
  `MonotonicInstant`.
- Tests, each red on its assertion against a stub first: `RequestShutdown` arms the last resort before it sets the run
  state, over a spy (stub: it holds the port and never arms it); the timer's first arming wins (stub: `exit_after`
  arming at each call); a beat interleaved with an `exit_after`, its spy `dump_traceback_later` calling it in between,
  ends with the exit's timer set last (stub: the beat without its second read); the context's exit interleaved the
  same way, its spy cancel calling `exit_after` in between, ends with the exit's timer set (stub: the exit without its
  second read); in a subprocess with a small margin, a request through `RequestShutdown` then the main thread held
  synchronously exits 1 the deadline plus the margin after the request, with the stack on stderr (stub:
  `RequestShutdown` never arming); the body raising then a close hanging, the same from the error (stub: the
  arming item doing nothing); the closes ending in time then a thread held, of `asyncio`'s default executor and of
  another pool as apprise's, the same from the request (stub: block 80's bound, which cancels). Kept as guards, green
  before: a beat after an exit set leaves it (block 20's), a stop ending in time exits 0. Block 20's tests of
  `shutdown_bound` that read the timer move to these paths.
- Committed in two steps, so that the block splits along them if it passes a bound (its estimate leaves 30 lines): the
  arming at the request and at the run's error, with the timer's first arming and its beat; then the timer left armed
  to the process's end, `cancel()` and the bound's `finally` removed, the conftest's fixture.
- The composition's wiring of the last resort (the port given to `RequestShutdown`, its delay, the arming item in the
  statement) is read in review, as block 20's bound's place was, with a hand-run mutation named in the block's report:
  a `LastResortExit` doing nothing in the composition, and the test it turns red.
- Docs: `docs/contributing/architecture.md` §10.1's row and §13's paragraph on the last resort tell the arming at the
  decision; the glossary's `last-resort exit`.
- **Why**: D3. The operator asked for the program always to keep its stop's budget (2026-12-06); the holistic review
  found a run ended by an error closing without bound. Arming at the decision and cancelling at the very end leaves
  only the opening's failure outside, its closes the webui's join under 5 s and the databases' synchronous close.

### Block 87, the signals handled when received

- `PosixProcess` installs one plain handler for its two signals at its entry, for the whole run, and gives the default
  ones back at its exit. CPython runs it at the main thread's next bytecode, a SQLite statement delaying it to its next
  check or its end (appendix C). The first signal writes its line and requests the shutdown, which arms the last
  resort in the handler and schedules the run state's change on the loop; the second writes its line and schedules the forced exit on
  the loop, by `call_soon_threadsafe`. The handler raises nothing: sqlite3 swallows an exit raised inside a progress
  handler, and a raise at any bytecode would preempt a synchronous function mid-write. The handover to the loop's
  handlers, its `call_soon` and `_install_loop_handlers`, goes.
- `shutdown_bound` arms its deadline when the shutdown is requested, by a task awaiting the run state's
  `wait_until_shutdown_requested()`, cancelled at its exit; the supervisor and the lifecycle no longer arm it, and
  `ShutdownBoundArmer` and their parameter go. The deadline then cuts a step of the start too, the login above all,
  "Shutdown deadline elapsed", exit 0.
- Tests, each red on its assertion against a stub first: a signal while the main thread is held synchronously, past
  the handover's turn, requests the shutdown before the hold ends (stub: block 85's `PosixProcess`); the second signal
  schedules the forced exit on the loop and raises nothing in the handler (stub: a plain handler raising `SystemExit`
  at the second signal); `shutdown_bound` armed by the run state's change, the supervisor arming nothing (stub: a
  bound that never arms); in a subprocess, the client's phase timeout made a parameter longer than the deadline, a
  stop requested during a login amuled never answers ends at the deadline, "Shutdown deadline elapsed", exit 0 (stub:
  block 85's bound, armed by the supervisor), a subprocess keeping the last resort out of pytest's process; in a
  subprocess, a real `SIGTERM` through `PosixProcess` while the start holds the main thread after the loop's first
  turn exits 1 the deadline plus the margin after the signal, with the stack on stderr (stub: block 85's
  `PosixProcess`, whose loop handler waits for the hold). The supervisor's and the lifecycle's tests lose their arming
  spies; `test_posix_process.py`'s tests of the handover go with it.
- Docs: `docs/contributing/architecture.md` gains a paragraph on the signals, which no page of `docs/` describes
  today; §3's "À l'arrêt demandé, il arme le délai d'arrêt" and §13's "Quand le `Supervisor` voit l'arrêt demandé, il
  arme le délai d'arrêt", which give the arming to the supervisor, tell the bound arming it at the request.
- **Why**: D8. The deadline starts at the request, so a stop during a login outlasting it ends by the deadline rather
  than by the last resort; and a signal is handled at the main thread's next bytecode, whatever holds the loop. The
  plain handler's path keeps three constraints: it raises nothing, its line written under `suppress(OSError)`, since
  `os.write` raises `BrokenPipeError` once stderr has no reader, which the start's handler does not guard today
  (appendix C), and a test with stderr on a closed pipe holds it; it takes no
  lock the main thread may hold (`os.write`, `faulthandler`'s C call, the lock-free timer and `call_soon_threadsafe`
  take none, Python 3.13.6); and every check-then-act of the main thread it may interrupt stays consistent (the
  timer's beat and its context's exit, block 85).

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
  statement's shape, read in review. (Corrected: block 85 moves those tests to the request's arming, `shutdown_bound`
  no longer arming the timer.) The run ended by an error and the thread held after the closes: block 85's subprocess
  tests; the signal while a step holds the process and the stop during the login: block 87's; each red against the
  stub its block names, the composition's wiring read in review with block 85's hand-run mutation (Corrected: blocks
  85 and 87).
- **The stop on the Docker stack**: block 40's three tests, `uv run pytest -m compose_integration --no-cov` in
  `packages/crawler`, green on `main` too, each checked red once by hand against a close outlasting the budget.

What must not change, and what holds it:

- The crawl: `git diff main -- packages/crawler/tests/composition/test_crawler_composition_wiring.py` empty at the top
  of the stack, its tests passing.
- The order the resources open and close in: the statement itself, read in review.
- The deadline cutting a stalled logout:
  `test_crawler_composition_wiring.py::test_the_shutdown_deadline_spares_the_run_then_cuts_a_logout_amuled_never_answers`;
  the databases' close on that path, `test_crawler_composition_closing_database.py`'s cancel, and the statement's shape
  (Corrected: block 90, the wiring test asserting no close).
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
- **`faulthandler`, measured in Wrap** (2026-12-06, block 80's tip, `/tmp/claude-1000/s/427473425131/scratchpad/probe85/`,
  `uv run python -I` in `packages/crawler`): armed from a thread other than the main one, its timer exits the process
  (exit 1 after 0.32 s, `from_thread.py`); left armed, it lets a normal exit through, exit 0 after 0.02 s, nothing
  written (`never_cancelled.py`); armed inside `asyncio.run`, it cuts its teardown waiting for an executor thread
  (exit 1 after 1.05 s for a 5 s thread, `teardown.py`), which, unarmed, waits for the thread to end (3.00 s for a
  3 s thread, `atexit_join.py`, which measures that teardown and not the interpreter's exit). (Corrected: block 85.)
- **The process's last threads, measured by pass 5 of the spec's review** (2026-12-06, block 80's tip,
  `/tmp/claude-1000/s/427473425131/scratchpad/myprobe85/`): apprise sends in pools of its own, not `asyncio`'s default
  executor, so `asyncio`'s teardown does not wait for them (`other_executor.py`: `asyncio.run` returned after 0.00 s)
  and the interpreter's exit joins them without bound (exit after 4.05 s for a 4 s thread); the timer armed cuts it
  (exit 1 after 1.54 s). The 300 s is the default executor's (`asyncio/constants.py`), which the crawler uses only for
  the webui's two bounded `to_thread` calls. A loop's signal handler runs at the loop's next turn
  (`loop_handler_held.py`: a signal at 0.10 s handled at 2.00 s); a plain handler blocked on a lock its interrupted
  thread holds never returns (`plain_handler_lock.py`). (Corrected: blocks 85 and 87.)
- **The plain handler and the stop, measured by pass 6 of the spec's review** (2026-12-06, block 80's tip,
  `/tmp/claude-1000/s/427473425131/scratchpad/myprobe87/`): a plain handler runs while the loop idles in its selector
  and while the main thread runs Python, and its `call_soon_threadsafe` wakes the loop; it waits for a SQLite statement
  to reach a check or end (one statement of 6.7 s without check: handled at 6.738 s for a signal at 0.20 s;
  `wal_checkpoint(TRUNCATE)` under the opener's check: no check during it, handled when it returns, 0.376 s then
  0.14 s in two runs for a signal at 0.05 s; `checkpoint_signal.py`), while the opener's check splits a `CREATE INDEX` of 6 M rows (4.81 s, at most 0.047 s
  between two checks). A silent amuled fails the login at the client's 10 s phase, a stop then clean at 10.34 s for
  deadlines of 3 s and 10 s on block 80; a spike of block 87's bound, armed from the run state's change, at 3 s cuts
  it 3.19 s after the signal, exit 0 (`login_stop.py`). A second signal during the databases' opening, the forced
  exit scheduled on the loop as block 87 does, writes "Shutdown requested during the start" then exits 1
  (`forced_during_opening.py`). `os.write(2, ...)` from a plain handler raises `BrokenPipeError` in the main thread
  once stderr has no reader (pass 7, `/tmp/claude-1000/s/427473425131/scratchpad/p7probe/handler_write_epipe.py`). The timer's context exit, read then cancelled, loses an `exit_after` between the two in 1 of 3
  schedules with a plain handler, 3 of 14 with another thread (`exit_timer_interleavings.py`); the beat re-reading its
  flag loses none in 51. (Corrected: blocks 85 and 87.)
