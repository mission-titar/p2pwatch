# Handoff: the crawler's composition read top to bottom (tier Spec)

Drafted by block 80's teammate from the block reports (#891, #892, #894 to #899, the collapsed "Block report" of each
pull request body), its own and the lead's notes; corrected by the closing block (90) with the holistic review
(`.reviews/composition-top-down-holistic.md`: 0 CRITICAL, 1 MAJOR, 10 MINOR) and the reports of blocks 85 (#901) and
87 (#902), inserted after it.
Spec: `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, decisions D1 to D8, a lot inserted before lot 5 of
`agents/specs/2026-11-04-v5-release-readiness.md`. It replaces D63 of lot 4d's spec (the composition in named steps)
and, in `agents/specs/2026-11-09-v5-fault-isolation.md`, the bounded shutdown's "the close after the deadline is
bounded, exit 0 is kept for a requested shutdown" (its section 6). The lot's base is `main` at `e19f75a8`.

## Current state

- **The crawl's run is one function, its resources in one `async with`** (D1, D5). `run_crawler` loads the config,
  builds what holds no resource (the clocks, the run state, the process, the exit timer, the database opener, the
  engine, the in-memory stores the webui reads), then enters `process`, `shutdown_bound(...)`,
  `closing_database(catalog)`, `closing_database(local)`, `serve_webui(...)`, the aMule client and
  `last_resort_armed_on_exit(...)`, in that order; the language closes them in the reverse order. Its body reads the
  node's id (now once every resource is open), builds the observability, the backoff and the file judge, the works and
  the lifecycle, runs it, then writes "Workers stopped." and "amuled session closing…"; "Databases closed: exiting."
  is written in the `else` of the `try` around the statement. `resource_stack`,
  `_run_then_close`, `_open_databases`, `_Databases`, `_SupervisedWorks`, `_serve_webui` and `shutdown_bound`'s `close`
  are gone. The ast-grep rule `no-exit-stack-in-composition` refuses `ExitStack` and `AsyncExitStack` in every
  package's `composition/`. `closing_database`, public for its test, closes a database on any way out, a cancel
  included.
- **The aMule client is a context manager** (D2). `open` and `close` became `AmuleApiClient.__aenter__` and
  `__aexit__`, their behaviour kept (amuled down and a refused password tolerated at the entry, a logout after any
  login in flight at the exit). A call on a client never entered raises `RuntimeError` ("amuleapi client never
  entered: called outside its async with"), no `ExpectedError`, so the supervisor counts it as a bug; after the exit,
  `ApiUnreachableError` as before. The tests enter their clients through the `enter` fixture
  (`tests/support/adapters/driven/amule_api/entered_clients.py`).
- **A stop held past its deadline ends by a last-resort exit, armed as soon as the stop is decided** (D3, D6; blocks
  20 and 85). `FaulthandlerLoopWatchdog` is `FaulthandlerExitTimer`, the one owner of `faulthandler`'s timer, armed on
  fd 2: the frozen loop's exit, and the driven port `LastResortExit`'s `exit_after(delay)`, whose first arming wins,
  the beats and the loop context's exit then setting it again with what remains (no lock, a plain signal handler
  interrupting them). `RequestShutdown` arms it, for the deadline plus `LAST_RESORT_MARGIN_SECONDS` (5 s), before it
  sets the run state: a signal and the webui's restart are bounded from the request. The statement's last item,
  `last_resort_armed_on_exit`, arms it on every way out of the body, before the logout: a run ended by an error is
  bounded from the error. Nothing cancels it but the process's end, `asyncio`'s teardown and the interpreter's exit
  included; `cancel()` is gone, and the crawler's tests cancel `faulthandler`'s timer at each teardown (an autouse
  fixture in `packages/crawler/tests/conftest.py`). A stop still held 5 s past the deadline writes every thread's
  stack on stderr and exits 1.
- **A signal is handled when it is received, the deadline counted from the request** (D8, block 87). `PosixProcess`
  installs one plain handler for `SIGTERM` and `SIGINT` at its entry, for the whole run, which CPython runs at the
  main thread's next bytecode, a SQLite statement delaying it to its next check or its end. The first signal writes
  its line and requests the shutdown, arming the last resort in the handler and scheduling the run state's change on
  the loop; the second schedules the forced exit on the loop (`call_soon_threadsafe`). The handler raises nothing,
  its write under `suppress(OSError)`. `shutdown_bound` arms its deadline itself, by a task awaiting the run state's
  request, so the deadline cuts a step of the start too, a login above all; `ShutdownBoundArmer` and the supervisor's
  and the lifecycle's arming are gone. The client's phase timeout is a keyword of `CrawlerComposition`, 10 s by
  default.
- **A stop's first line** reads "Shutdown requested: stopping, clean close… (Ctrl-C again to force)" (block 25, the
  operator's choice): the old "finishing in-flight searches" promised searches the supervisor cancels.
- **One function builds every work the supervisor runs** (D4). `supervised_works` (`composition/supervised_works.py`)
  returns, in start order, the webui's thread watch, the status reading, the download and source tracking where
  `download` is configured, one search per channel and keyword, the stall watch, then one notifier's work per
  service, each as `SupervisedWork(work=<Class>(...), time_limit=...)`. It builds the cataloguer, the backoff saver,
  the search worker, the tracking's shared stores and steps; the run's body builds the backoff and the file judge,
  which the lifecycle reads too, and passes them in, with the webui's `is_alive` and `relaunch`, the observability's
  outbox, notifier and service parts. The webui's start and join timeouts live in `served_webui.py`
  (`WEBUI_START_TIMEOUT_SECONDS`, `WEBUI_JOIN_TIMEOUT_SECONDS`). The run's body logs each work's time limit at
  `DEBUG`, as before. `keyword_searches`, `AmuleClientWorks`, `works_in_start_order`, `DownloadSteps`,
  `amule_client_works.py`, `notification_sending.py` and `CrawlerComposition._supervised_works` are gone. The tests
  build the works through one builder, `build_supervised_works` (`tests/support/composition/supervised_works.py`), and
  `FakeNotifier(hanging=...)` is the one double hanging a send.
- **The node's stop is timed on the Docker stack** (D7): three `compose_integration` tests stop the core by `docker
  compose stop` (amuled answering, then `ed2k` paused) and by the webui's restart, and read its state, exit code and
  log against the smoke's 5 s deadline plus the 5 s margin.
- **The amuleapi fake server drops a request its client abandoned** (`FakeAmuleApiServer._serve_http` returns on an
  `http.disconnect`), which made the clean stop's test flaky.
- **`compose_integration` passes whole under Docker Desktop**: `docs/contributing/testing.md` §3.4 no longer warns that
  the completion test fails there (21 passed on 2026-12-06, context `desktop-linux`).

## Accepted limits

The spec's section 6, as blocks 85 and 87 corrected it (the operator's choices, 2026-12-06):

- A start whose opening fails, an item of the statement raising at its entry, closes what it had opened before the
  last resort is armed: the webui's join under its 5 s, the databases' synchronous close, unbounded. A close's failure
  then chains onto the first error.
- A signal during one SQLite statement is handled when the statement reaches the opener's check or returns (the
  reclaim's `wal_checkpoint(TRUNCATE)`, `VACUUM`'s final rewrite, any statement past the opening); the last resort
  and the deadline count from then. The migrations and the reevaluation otherwise stop at their next check, exit 0.
- A stop during the start's asynchronous steps that outlast the deadline, a trickled login above all, ends by the
  deadline, "Shutdown deadline elapsed", exit 0, where `main` ran the step to its end.
- The process leaves the last resort armed when the run returns, for its end to cancel; the crawler's tests cancel it
  at each test's teardown.
- The last resort's exit reads like a crash (exit 1, the stacks); the databases are then closed by the process's exit.
- At the longest deadline the config accepts (25 s), the 5 s margin reaches Docker's 30 s grace: Docker's kill may come
  first, without the stacks. The shipped deadline (10 s) leaves 15 s.
- On a node's first start, the dashboard's identifier is blank until the client's login returns.
- A forced stop during the databases' opening: block 87 schedules the forced exit on the loop, so "Shutdown requested
  during the start" shows again before "Forced shutdown." and the exit 1.
- In the in-process tests, a stop past its deadline plus 5 s, counted from its request, ends pytest with exit 1, the
  stacks shown only under `-s`.
- The command line still reaches the composition through the `CrawlerRunner` port.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #891 | `refactor/amule-client-context-manager` | the aMule client a context manager (the spec in its first commit) | 498, 16 (300, 14) |
| 20 | #892 | `fix/shutdown-last-resort-exit` | the last-resort exit | 412, 9 (400, 9) |
| 25 | #894 | `test/clean-stop-writes-its-lines` | the clean stop's lines guarded, its first line reworded | 94, 5 (90, 5) |
| 30 | #895 | `refactor/crawl-in-one-async-with` | the crawl's resources in one `async with` | 483, 7 (340, 6) |
| 40 | #896 | `test/stop-within-its-budget` | the node's stop timed on the Docker stack | 138, 2 (120, 2) |
| 50 | #897 | `refactor/keyword-searches-in-client-works` | the client's works build each keyword search | 385, 4 (200, 4) |
| 60 | #898 | `refactor/supervised-works-function` | the client's works built by one function | 481, 8 (450, 6) |
| 70 | #899 | `refactor/download-works-in-supervised-works` | the download and source tracking in it too | 499, 7 (250, 4) |
| 80 | #900 | `refactor/every-work-in-supervised-works` | the webui's watch and the notifier's works in it too | 494, 12 (350, 8) |
| 85 | #901 | `fix/last-resort-armed-at-any-stop` | the last resort armed as soon as the stop is decided, cancelled only by the process's end | 407, 14 (470, 15) |
| 87 | #902 | `fix/signals-handled-when-received` | one plain signal handler for the whole run, the deadline armed at the request | 339, 15 (420, 16) |
| 90 | #TBD | `docs/composition-top-down-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | 410, 12 (50, 4) |

- **12 blocks**, blocks 85 and 87 inserted in Wrap (below); each measured by the workflow's commands against its parent
  branch, as its report states; the estimates are the spec's section 5. The lot at block 90's tip: 61 files, +2 400 /
  -1 747 outside `agents/` (`git diff --shortstat main...HEAD`, 2026-12-06).
- **Close to the 500-line bound**: blocks 10 (498), 30 (483), 60 (481), 70 (499) and 80 (494). A fix-back in any of
  them may pass it. No block passed a bound in its final state; block 30 first did (below).
- **Block 30 first measured 545 lines and 8 files** (commit `2181a7de`, never pushed). Of the two cuts the lead
  offered, the operator chose to move its clean stop test into a new block 25 ahead of it, rather than defer the
  backoff and the file judge's move to block 60. The spec was corrected in Act (`(Corrected: ...)` marks, commit
  `d0a0f193` on block 25's branch), reviewed twice more (passes 3 and 4) and approved again by the operator before
  blocks 25 and 30 resumed.
- **Blocks 85 and 87, inserted in Wrap**: the holistic review found the closes of a run ended by an error unbounded;
  the operator chose the general fix, the last resort armed as soon as the stop is decided, whatever its cause, and
  cancelled only by the process's end (block 85). Pass 5 of the spec's review, on that correction, found a signal
  handled only at the loop's next turn, which a step holding the loop delays; the operator chose "the principle of a
  signal, to be handled when received" and the deadline counted from the request (block 87). The spec was corrected
  (commit `306a7e06` on block 85's branch: D3 and the new D8, sections 2, 4 and 6, appendix A's blocks 20, 85 and 87,
  appendices B and C), reviewed in passes 5 to 7, and approved by the operator "even if verbose as additions" before
  block 85 started. Block 90, already written, was rebased onto block 87, one conflict resolved in
  `crawler_composition.py` (the statement's bound and `closing_database`).
- **Departures, per block** (each as its report states it; the lasting ones written `(Corrected: ...)` in the spec):
  - **10**: the contracts' clients are entered by their module's `serve` with `run_until_complete`, the contracts'
    client fixtures being synchronous; the pacing tests and `test_keyword_search.py`'s client run under an `async
    with` of their own on the virtual-time loop, re-indented; the compose smoke's shared-hashes script, a string,
    enters its client with an `async with`; the tests whose subject was a first call logging in let the entry's login
    fail first; nine tests renamed for what they test; the bug a plain `RuntimeError`.
  - **20**: the in-process tests spy on `faulthandler`'s two callbacks under the real `FaulthandlerExitTimer`, the
    `no-protocol-base` rule refusing a structural `Protocol` in `src`; `run_in_a_child` moved to
    `tests/support/child_process.py`; `architecture.md` §13 gains "Un arrêt retenu sort en 1".
  - **25**: the fake server's test drives a `POST` to the logout, which reads no body, so the unfixed fake's red is
    the assertion's; it calls the private `_serve_http`.
  - **30**: `_closing` for `contextlib.closing` (D2, corrected); `_supervised_works` stayed a method; the rule's scope
    every package's `composition/`; `test_crawler_composition_shutdown_bound.py` lost the two tests of the bound's
    `close`.
  - **40**: each test reads the core's state with its exit code; `docker compose stop --timeout 30`, deploy's grace;
    the deadline read from `tests/smoke/crawler.yml`, the margin a constant of the test; the restart awaits the exit
    with `docker compose wait`.
  - **50**: the moved time limit test lives in a new module, the virtual-time loop's
    (`test_amule_client_works_searches.py`, later `test_supervised_works_searches.py`), a synchronous test warning
    under the other module's `asyncio` mark; `test_each_channel_and_keyword_searches_in_its_own_task` stays in
    `test_keyword_search.py`; the searches iterate `search_worker.channels`.
  - **60**: `DownloadSteps`' test a new module, `test_amule_client_works_download_steps.py`;
    `_supervised_works` still a method (the webui's watch and the notifier's works were built from `_Observability`);
    `architecture.md` §10.3 and §12 named `supervised_works` already.
  - **70**: none; the docs item reduced to §12's row of `amule_client_works.py`.
  - **80**: the function takes the webui's `is_alive` and `relaunch` (the watch's own two callback types) rather than
    `ServedWebui`, so the tests running every work's turn pass a thread that runs; it builds the cataloguer and the
    backoff saver, taking the file judge and the backoff's writer; the notifier's works' tests went through a renamed
    module, `test_supervised_works_notification_sending.py`, their harness in a new
    `tests/support/composition/supervised_works.py` (below, Pitfalls); `FakeNotifier` gains `hanging=`, a service
    whose sends never end, since the function takes one notifier; `tach.toml` gains the composition's two port
    dependencies (`backoff_state_writer`, `notifier`).
  - **85**: `faulthandler` armed on fd 2 (`partial(faulthandler.dump_traceback_later, file=2)`), since a handler
    arming it under `capsys` met a `sys.stderr` with no descriptor; `FakeLastResortExit`, a spy calling back with each
    delay; `last_resort_armed_on_exit` public, typed by the port; the compose test imports
    `LAST_RESORT_MARGIN_SECONDS`; the children stay in `test_crawler_composition_shutdown_bound.py`; the context
    exit's second read in step 1, with the beat's.
  - **87**: the client's phase timeout a keyword of `CrawlerComposition`, 10 s by default, the wiring module building
    the composition without it; the real `SIGTERM`'s child beside block 85's children; block 85's children request
    through the requester the bound yields; `test_posix_process.py`'s handover tests deleted or collapsed;
    `is_signalled()` kept for the opener's check; `tach.toml`: the composition depends on the run state's reader.
  - **90**: `_closing` made public as `closing_database` for its test, which cancels inside it rather than raising,
    the deadline's path; the review's optional deadline-cut stop reading both databases closed not written, the unit
    test and the statement's shape holding the close; the shared builder takes the client, built by
    `amule_api_client` beside it, and reads the golden targets for every module;
    `test_each_channel_and_keyword_searches_in_its_own_task` renamed `test_no_search_waits_for_another`, its claim;
    three findings left to block 85, which took them; #892's departure left unmarked in appendix A's block 20, which
    block 85's correction kept, its in-process spies since deleted by block 85.

## The holistic review's findings, and their exits

Over `git diff origin/main...origin/refactor/every-work-in-supervised-works` at `2748048b`. On the accepted limit, the
operator chose a broader fix (2026-12-06): block 85, inserted below the closing block, took it with the two findings on
the same timer. Every other finding is fixed in block 90.

| Severity | Finding | Exit |
|---|---|---|
| MAJOR | No test checked that a database closes when the run unwinds on an exception: `resource_stack`'s test went in block 30, and the wiring test of the deadline asserts no close | fixed: `closing_database` public, `test_crawler_composition_closing_database.py` (a cancel inside it leaves the database closed), red against the review's mutation M2; appendix B and "What must not change" below name it |
| MINOR | `_Observability`'s `node_metric_store`, `open_alert_store` and `status_reading_store` read nowhere | fixed: the three fields and `_observability`'s parameter feeding the third deleted |
| MINOR | `cancel()` left `exit_after`'s flag set, so an open loop context's beats no longer moved the timer | block 85: `cancel()` removed, the timer left armed to the process's end |
| MINOR | The accepted limit names a start that fails only: a run ending without the shutdown armed, and a close failing after the deadline cut the body, now exiting as a crash | block 85, then block 87: the last resort armed as soon as the stop is decided, at the request or the run's error, cancelled only by the process's end; the deadline armed at the request; section 6 corrected |
| MINOR | Block 60's two reds were a `ValueError` before the assertion, never watched on it later | fixed: both watched red on their assertions against mutations (below) |
| MINOR | One quantity, three names (`CLOSE_TIMEOUT_SECONDS`, `close_margin_seconds`, the compose test's `_LAST_RESORT_MARGIN_SECONDS`), the constant bounding no close; the exit timer's test builder named `watchdog()` | block 85: `LAST_RESORT_MARGIN_SECONDS`, imported by the compose test, `close_margin_seconds` gone with the bound's timer, `exit_timer()` |
| MINOR | `FakeHangingNotifier` and `FakeNotifier(hanging=...)` both hang a send | fixed: `FakeHangingNotifier` and its contract exemption deleted |
| MINOR | Four test-side builders of the works, one of them rebuilding the searches' list by hand | fixed: one builder for the three modules; `_Searches.works` described as the test's own list, its per-task test kept to its claim |
| MINOR | Three lasting departures not marked in the spec (#892, #897, #898) | fixed for #897 and #898, marked `(Corrected: ...)`; #892's left unmarked in appendix A's block 20, which block 85 rewrote, the spies it names since deleted by block 85 |
| MINOR | Two bare "§6" references in the composition | fixed: dropped |
| MINOR | `testing.md`'s Docker Desktop count against the blocks' reports; CI's stop timings listed as not validated | fixed: the suite run under Docker Desktop (21 passed), the warning made a dated note; CI's timings moved to what was validated |

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | the entry's login (`assert 0 == 1`), a call after a tolerated unreachable entry, the refused password's warning, the exit's logout, a call after the exit (`DID NOT RAISE ApiUnreachableError`), an exit during a login, a `401` during the exit, a client never entered (`DID NOT RAISE RuntimeError`); over a stub entry and exit | |
| 20 | the adapter's four over empty `exit_after` and `cancel`; the bound's arming and cancel, its three hangs (`assert 0 == 1`) over a stub using neither; its two in-time paths over a stub that arms and never cancels (`At index 0 diff: 1 != 0`) | |
| 25 | the fake server's abandoned request (`At index 0 diff: [<Request('POST', ...logout?')>] != []`); `test_posix_process.py`'s five reads of the line; the clean stop test by a mutation, two lines swapped (`At index 0 diff: 'amuled session closing…' != 'Workers stopped.'`) | the flake measured 14 failures in 60 runs before the fake's fix, 0 in 30 after |
| 30 | the rule over a stub matching nothing (`MMMMM`), then on the tree before the stack went (7 errors); block 25's test by the same mutation on the new run | the refactor by the wiring tests, unchanged |
| 40 | by hand, the image rebuilt: a database's close sleeping 15 s (`('exited', '1') == ('exited', '0')`, `Timeout (0:00:10)!`) for the stop and the restart; the webui's join sleeping 15 s for the frozen `ed2k` | |
| 50 | the moved time limit test by a mutation, the searches' limit the margin (`At index 3 diff: 'keroro 01' != 'keroro 04'`) | |
| 60 | 10 moved tests over a stub returning `[]` (8 on their assertion, 2 in `_named`'s unpacking); `DownloadSteps`' new test by a mutation | the two unpacking reds watched on their assertions in block 90 |
| 70 | 4 moved tests over a stub building no tracking (`At index 1 diff: "search 'keroro' amuled ed2k" != 'download tracking amuled'`); five wiring tests | |
| 80 | 7 tests over a stub with the new signature building neither the watch nor the notifier's works: the start order (`At index 0 diff: 'status reading amuled' != 'webui thread watch'`, three cases), the notifier's works' time limit (`assert [] == [('notificati...seconds=305))]`), a hanging service (`assert [] == [(<Audience.O...ode_id='n1'))]`), the bugs a minute apart (`(0, [30, 30]) == (50, [5, 5])`), the one service's alert (`assert [] == [WorkBugsAler...node_id='n1')]`); checked again on the final layout | the wiring tests unchanged |
| 85 | `RequestShutdown` arming before the run state (`assert ([], True) == ([(datetime.t...False)], True)`), the first arming winning, the beat's and the context exit's second reads (`Right contains one more item: 'at 0 s: set to 15 s, exit True'`); in children, a main thread held once requested, a close hanging once the body raised, a thread held once closed in time, of `asyncio`'s executor and of another pool (`assert 0 == 1`, `returncode=0, stderr=''`) | each against the stub the spec names; the wiring by a hand-run mutation, no test red (read in review) |
| 87 | a signal while the main thread holds the loop (`assert (False, []) == (True, ['request_shutdown'])`), the second signal raising nothing in its handler (`assert (1, []) == (1, ['after t...cond signal'])`), a signal once stderr has no reader (`BrokenPipeError`); in children, a real `SIGTERM` while the start holds the main thread (`assert 0 == 1`), the deadline armed at the request (`DID NOT RAISE ShutdownDeadlineError`), a stop during a login past the deadline (`assert 1 == 0`, `Timeout (0:00:05.250000)!`) | each against the stub the spec names |
| 90 | `closing_database`'s cancel against the review's M2, a close on a clean exit only (`Failed: DID NOT RAISE ProgrammingError`); block 60's channel test against the searches handed the other channel's part (`At index 0 diff: 'channel amuled ed2k' != 'channel amuled kad'`), its interval test against the stall watch's `look_interval` set to `no_progress_alert_after` (`At index 1 diff: datetime.timedelta(seconds=120) != datetime.timedelta(seconds=2)`) | each mutation restored from a copy under `PYTHONDONTWRITEBYTECODE=1`, `git diff` empty after |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader opens the crawl's run | `no-exit-stack-in-composition` and its tests; `git grep -n -E 'AsyncExitStack\|enter_async_context\|push_async_callback\|stack\.callback' -- packages/crawler/src/p2pwatch/composition` empty (block 90's tip, 2026-12-06); that no other function enters a resource, read in review |
| A reader looks for what the crawler runs | `git grep -n 'SupervisedWork(' -- packages/crawler/src`: 7 lines, all in `supervised_works.py` (block 90's tip, 2026-12-06); `test_supervised_works.py::test_the_works_over_a_client_track_its_downloads_on_a_node_that_downloads_alone` asserts the start order |
| Code calls the aMule client outside its `async with` | `test_amule_api_client.py::test_a_call_on_a_client_never_entered_is_a_bug_asking_nothing`; `open` and `close` gone, mypy refusing them |
| A close blocks the process after the shutdown is requested | `test_crawler_composition_shutdown_bound.py::test_a_main_thread_held_once_requested_exits_1_past_the_margin_with_every_stack` (85) |
| A second close hangs after the deadline cut the first | `::test_an_exit_hanging_once_the_deadline_cut_another_exits_1_past_the_margin` |
| The deadline runs out before the closes, then the logout hangs | `::test_an_exit_hanging_once_the_deadline_cut_the_body_exits_1_past_the_margin` |
| A stop whose closes end in time | `::test_a_body_ending_in_time_exits_0`, `::test_a_deadline_cutting_one_exit_the_others_closing_in_time_exits_0` (renamed in 85) |
| A signal, then a step in Python holds the process | `::test_a_sigterm_while_the_start_holds_the_main_thread_exits_1_past_the_margin` (87) |
| A stop requested during a login that outlasts the deadline | `::test_a_stop_during_a_login_outlasting_the_deadline_is_cut_at_the_deadline_exit_0` (87) |
| The run ends on an error, then a close hangs | `::test_a_close_hanging_once_the_body_raised_exits_1_past_the_margin` (85) |
| The closes end in time, then a thread holds the process | `::test_a_thread_held_once_closed_in_time_exits_1_past_the_margin`, a thread of `asyncio`'s executor and one of another pool (85) |
| `docker compose stop` on the node | `test_compose_smoke.py::test_a_compose_stop_of_the_core_exits_0_before_its_deadline` |
| The same, `ed2k` frozen | `::test_a_compose_stop_with_ed2k_frozen_exits_0_once_the_deadline_cuts_the_logout` |
| The webui's restart | `::test_the_webui_s_restart_exits_the_core_0_before_its_deadline` |

## What must not change

| Check | Result |
|---|---|
| The crawl as the wiring tests drive it | `git diff main -- packages/crawler/tests/composition/test_crawler_composition_wiring.py` empty at block 90's tip, its tests passing (2026-12-06) |
| The order the resources open and close in | the statement, read in review |
| A deadline cutting a logout amuled never answers | `test_crawler_composition_wiring.py::test_the_shutdown_deadline_spares_the_run_then_cuts_a_logout_amuled_never_answers`; the databases' close on that path, `test_crawler_composition_closing_database.py` and the statement's shape |
| The loop watchdog's exit | `test_faulthandler_exit_timer.py::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack` |
| Docker's grace | `test_crawler_composition_stop_grace.py`, its constant renamed alone (block 85) |
| The clean stop's lines | `test_crawler_composition_clean_stop.py::test_a_clean_stop_writes_its_three_lines_on_stderr_in_order`; the first line, `test_posix_process.py`; the deadline's, `test_argparse_command_line.py` |

## The lot's counts

- **Fix-backs: none. Cascaded rebases: none. Runs re-triggered: none**, over the 11 blocks pushed: one `PR` run per
  pull request, at its first push (`gh run list --branch <head>`, one run each): #891 `47642122203`, #892
  `47643611379`, #894 `47657610584`, #895 `47658532805`, #896 `47662103719`, #897 `47663306873`, #898 `47664777067`,
  #899 `47665941261`, #900 `47668888068`, #901 `47688732622`, #902 `47691329887`, each green. No body called unreadable so far (the operator has not read the stack yet).
- **Blocks 85 and 87's insertion**: below the closing block, not yet pushed, which its teammate rebased onto block 87
  (`git rebase --onto`), the lead's own attempt having conflicted in `crawler_composition.py`; no pushed branch moved,
  no run re-triggered.
- **Block 25's insertion**: the stack re-initialised locally twice (`gh stack unstack --local`, then `gh stack init`
  of every branch); `gh stack submit` appended the new pull requests to the GitHub stack (#893) with no GitHub unstack
  needed, and re-triggered no run. The lead rebased block 30 onto block 25, cleanly, the clean stop's test file being
  byte-identical.
- **The lead re-woke two teammates** whose background Docker run had ended without waking them (blocks 30 and 40).
- **The spec's review**: pass 3 found the clean stop test flaky (12 failures in 20 runs on block 20's tree: the
  amuleapi fake server handled a search's `POST` cut by the shutdown as an empty body) and the stop's first line false
  on `main` ("finishing in-flight searches" while the supervisor cancels every work), a class 2 defect the operator
  chose to fix in block 25.
- **The spec's review in Wrap, passes 5 to 7**, over the correction for blocks 85 and 87: pass 5 measured the process's
  last threads (apprise's sends in pools of their own, which the interpreter's exit joins without bound and the timer
  cuts), a loop's signal handler waiting for the loop's next turn, and a plain handler blocked on a lock its
  interrupted thread holds; pass 6 the plain handler and the stop (a SQLite statement delaying it, a login stop cut at
  the deadline, the forced exit during the opening, the timer's interleavings); pass 7 a plain handler's `os.write`
  raising `BrokenPipeError` once stderr has no reader. Their measures are the spec's appendix C.
- **The operator's choices**: the spec (2026-12-05); block 25 inserted rather than the backoff's move deferred, and the
  first line reworded there (2026-12-06); on the holistic review's accepted limit, the last resort armed as soon as the
  stop is decided and cancelled only by the process's end, the deadline counting from the request, and "the principle
  of a signal, to be handled when received" (blocks 85 and 87, 2026-12-06); the corrected spec approved "even if
  verbose as additions"; lot 7's `BACKLOG.md` entry amended (2026-12-06).

## For lot 7 (the operator pages)

- The last-resort exit: a stop held 5 s past `shutdown_deadline_seconds`, counted from the request or the run's error,
  exits 1 with every thread's stack on stderr; Docker starts the node again when the stop came from the webui's
  restart. No page outside `docs/contributing/` tells it (the spec's adjacent item).
- A signal is handled at once, whatever holds the loop, and the deadline counts from it: a stop during a login that
  outlasts the deadline ends by "Shutdown deadline elapsed", exit 0.
- A stop's first line now reads "Shutdown requested: stopping, clean close… (Ctrl-C again to force)"; no page of
  `docs/` quoted the old one.

## For lot 5

- The webui's off-loop reads build on this composition: the webui is entered in the run's one `async with`
  (`serve_webui`), its thread relaunched by the watch `supervised_works` builds from its `is_alive` and `relaunch`.

## Pitfalls learned

- **A background wait that never woke**: twice a teammate waiting on a background Docker suite was not woken when it
  ended (blocks 30 and 40), and the lead's own wait on `pgrep -f '<pattern>'` never ended, `pgrep -f` matching the
  waiting loop itself. Wait on a line of the log instead (`until grep -q ... log`).
- **Serena missed references**: `find_referencing_symbols` on `open` and `close` missed the compose smoke's script, a
  string (10); on `DownloadSteps` it answered `{}`, then missed `supervised_works.py` and both test modules (70);
  `safe_delete_symbol` refused `keyword_searches`, `AmuleClientWorks` and `DownloadSteps` on lines already gone
  (50, 60, 70); in block 80 its index still listed old lines of `crawler_composition.py` for `notification_sending`.
  `git grep -w` was the reliable list; each module was deleted by hand.
- **git pairs a rename only at 50 % alike or more**: block 20's adapter rename paired at 52 %; block 80's notifier
  tests, renamed with their harness inline, paired at 45 % only, the block then measuring 724 lines; the harness went
  to `tests/support/composition/supervised_works.py` and the rename paired at 71 %. A module re-created at a renamed
  path is counted against the old content (60).
- **A moved line costs twice**, in its deleted hunk and its added one, and a body's deeper indent changes every line
  moved into it (30).
- **An `async with` refuses a synchronous context manager**: mypy reports `"closing[Connection]" has no attribute
  "__aenter__"`, the run a `TypeError` (30). Each item of a parenthesised `async with` runs inside the ones before it
  (30).
- **Under `capsys`, a run that reaches the lifecycle fails on `io.UnsupportedOperation: fileno`**,
  `faulthandler.dump_traceback_later` needing a descriptor: use `capfd` (30).
- **A synchronous test on the virtual-time loop cannot join a module whose `pytestmark` is `asyncio`** without a
  `PytestWarning` (50).
- **`docker compose wait` exits with the container's exit code** (40); ruff's TID251 refuses `Callable` and
  `NamedTuple` in tests too (40); `ed2k` paused is unpaused in a `finally` (40).
- **The clean stop's flake rate varies between samples** (12 and 10 in 20, then 3 in 20 and 11 in 40): a short sample
  on an unfixed fake can pass (25).
- **`exit_after` left a flag `cancel()` did not clear** (20): gone with `cancel()` in block 85.
- **`faulthandler.dump_traceback_later` under pytest's `capsys`** raises `UnsupportedOperation: fileno` with its
  default file, a signal's handler included: armed on fd 2 (85).
- **A missing conftest fixture stays hidden** while later crawls reset the timer: it shows only when a crawl is
  followed by more than its deadline plus 5 s of other tests (85, the suite under `-s` ending at 97 %).
- **Serena's `find_referencing_symbols` on `FaulthandlerExitTimer/cancel` returned nothing**; `git grep` found the
  bound's `finally` and the adapter's test (85).
- **`signal.raise_signal` runs a plain handler before it returns**: a handler's exception comes out of that call (87).
- **The plain handler sets no wakeup descriptor**: an idle loop wakes because Linux gives a process-directed signal to
  the main thread; one delivered to another thread would wait for the loop's next event (87).
- **A child test of a stop during a login must keep the accepted connection open**: closed, the login fails at once,
  tolerated, and the stop ends cleanly without the deadline (87).
- **Each red run of a child waits out its hold**: 10 s for a held thread or `SIGTERM`, 5.25 s for the login (85, 87).
- **The local hook refuses a shell command holding a long dash**, a grep pattern included (30).
- **Serena's `rename_symbol` reaches no keyword argument and no name in a docstring or a comment** (90, before the
  margin's renames went to block 85): a parameter is no symbol, `close_margin_seconds` refused as one;
  `CLOSE_TIMEOUT_SECONDS`, renamed, stayed in two docstrings and a comment. `git grep -w` lists them.
- **A block written before the blocks inserted below it conflicts on rebase** where both touch one statement (90 over
  87, `crawler_composition.py`): the closing block resolved it, then `git grep -w` of every name blocks 85 and 87
  removed (`cancel`, `CLOSE_TIMEOUT_SECONDS`, `close_margin_seconds`, `ShutdownBoundArmer`, `arm_shutdown_bound`)
  found none left in `packages/`.
- **A dated warning outlives its cause**: `testing.md` held the completion test failing under Docker Desktop
  (measured 2026-09-22 and 2026-10-11), when blocks 10, 30, 40, 80, 85, 87 and 90 ran it green there (90).

## Not validated

- **The integration suites outside `compose_integration`**: blocks 50 to 80 changed no request, no stop and no
  resource; block 10 ran `api_integration`, `download_integration` and `orchestration_integration` against a
  throwaway amuled, blocks 85 and 87 `tests/integration/test_crawler_loop.py` (1 passed each).
- **`compose_integration` under Docker Desktop at each block**: blocks 10, 30, 40 and 80 ran it locally (18, 18, 21
  and 21 passed, the completion test included; block 80's in 4 min 46 s at `1771912a`), block 90 at `2748048b` (21
  passed in 4 min 46 s, 2026-12-06), before its own changes, blocks 85 and 87 at their tips (21 passed in 5 min 1 s
  and 4 min 44 s), and block 90 at its rebased tip, `d8fc9bfb` (21 passed in 4 min 45 s); blocks 20, 25, 50, 60 and 70 left it to CI.
  Validated on CI's runners: every pull request's run passed `build-and-verify (amd64)` and `(arm64)`, which run the
  suite, the three stops included from #896 on (20 passed, 1 skipped, read in #896's run `47662103719` and #900's
  `47668888068`).
- **The last resort's exit on a running node**, beyond the subprocess tests and block 40's red checks by hand: a
  close held past the deadline plus 5 s through the request's arming, and a stop during a login, on the assembled
  Docker stack (85, 87).

## `BACKLOG.md`

Reconciled by block 90: the lot shipped no entry of `BACKLOG.md`, and no finding left one to add. Lot 7's entry now
names the composition lot's behaviour, its last-resort exit included, so its operator pages tell it (the operator's
agreement, 2026-12-06; the section above, and the spec's adjacent items).

## Friction

- **The bound**: five of nine blocks within 20 lines of 500; block 30 passed it and cost an inserted block, a spec
  correction and two review passes.
- **Serena's index**, stale after edits made outside it, in every block that deleted a symbol.
- **Background waits** that did not wake their teammate (30, 40).
- **The closing block**: estimated at 50 lines, measured 410 once 8 of the review's 11 findings were fixed; the test
  builders' merge alone took 330 (its four modules). Written before blocks 85 and 87, it was cut back once (the
  timer's findings handed to block 85, its unpushed commits rewritten), then rebased onto them.
- **Wrap's two inserted blocks**: one finding on an accepted limit grew into two blocks and three more passes of the
  spec's review.

## Next step

The lead re-stacks blocks 85, 87 and 90, this block's pull request opens, then the operator reads the stack and merges
it with `gh stack merge --rebase`, the lead first rebasing it onto `main` if it moved. The lot
changes what the image ships; a release is the operator's decision, v5 planned after lots 5 to 7. Then lot 5, the
webui.
