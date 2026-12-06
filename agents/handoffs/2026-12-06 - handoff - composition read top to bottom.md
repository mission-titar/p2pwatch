# Handoff: the crawler's composition read top to bottom (tier Spec)

Drafted by block 80's teammate from the block reports (#891, #892, #894 to #899, the collapsed "Block report" of each
pull request body), its own and the lead's notes; to be corrected by the closing block (90) with the holistic review.
Spec: `agents/specs/2026-12-05-composition-read-top-to-bottom.md`, decisions D1 to D7, a lot inserted before lot 5 of
`agents/specs/2026-11-04-v5-release-readiness.md`. It replaces D63 of lot 4d's spec (the composition in named steps)
and, in `agents/specs/2026-11-09-v5-fault-isolation.md`, the bounded shutdown's "the close after the deadline is
bounded, exit 0 is kept for a requested shutdown" (its section 6). The lot's base is `main` at `e19f75a8`.

## Current state

- **The crawl's run is one function, its resources in one `async with`** (D1, D5). `run_crawler` loads the config,
  builds what holds no resource (the clocks, the run state, the process, the exit timer, the database opener, the
  engine, the in-memory stores the webui reads), then enters `process`, `shutdown_bound(...)`, `_closing(catalog)`,
  `_closing(local)`, `serve_webui(...)` and the aMule client, in that order; the language closes them in the reverse
  order. Its body reads the node's id (now once every resource is open), builds the observability, the backoff and the
  file judge, the works and the lifecycle, runs it, then writes "Workers stopped." and "amuled session closing…";
  "Databases closed: exiting." is written in the `else` of the `try` around the statement. `resource_stack`,
  `_run_then_close`, `_open_databases`, `_Databases`, `_SupervisedWorks`, `_serve_webui` and `shutdown_bound`'s `close`
  are gone. The ast-grep rule `no-exit-stack-in-composition` refuses `ExitStack` and `AsyncExitStack` in every
  package's `composition/`.
- **The aMule client is a context manager** (D2). `open` and `close` became `AmuleApiClient.__aenter__` and
  `__aexit__`, their behaviour kept (amuled down and a refused password tolerated at the entry, a logout after any
  login in flight at the exit). A call on a client never entered raises `RuntimeError` ("amuleapi client never
  entered: called outside its async with"), no `ExpectedError`, so the supervisor counts it as a bug; after the exit,
  `ApiUnreachableError` as before. The tests enter their clients through the `enter` fixture
  (`tests/support/adapters/driven/amule_api/entered_clients.py`).
- **A stop held past its deadline ends by a last-resort exit** (D3, D6). `FaulthandlerLoopWatchdog` is
  `FaulthandlerExitTimer`, the one owner of `faulthandler`'s timer: the frozen loop's exit, and `exit_after(delay)`,
  which sets the timer once, the beats and the loop context's exit no longer touching it, and `cancel()`. Arming
  `shutdown_bound` reschedules its deadline and calls `exit_after(deadline + CLOSE_TIMEOUT_SECONDS)`, 5 s; its exit
  cancels the timer in a `finally` once everything inside has closed. Every close of the run now sits inside the
  bound. A stop still held 5 s past the deadline writes every thread's stack on stderr and exits 1.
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
  `amule_client_works.py`, `notification_sending.py` and `CrawlerComposition._supervised_works` are gone.
- **The node's stop is timed on the Docker stack** (D7): three `compose_integration` tests stop the core by `docker
  compose stop` (amuled answering, then `ed2k` paused) and by the webui's restart, and read its state, exit code and
  log against the smoke's 5 s deadline plus the 5 s margin.
- **The amuleapi fake server drops a request its client abandoned** (`FakeAmuleApiServer._serve_http` returns on an
  `http.disconnect`), which made the clean stop's test flaky.

## Accepted limits

The spec's section 6, unchanged by the blocks:

- The last resort arms once the supervisor runs: a signal during the start leaves the start's tail unbounded (the
  webui's start, the login up to its 60 s bound, the node's id, the reevaluation's stop). A start that fails closes
  what it had opened under each resource's own bounds, a close's failure chained onto the first error.
- Once the statement has closed, `asyncio`'s teardown still waits up to 300 s for an executor thread, such as a send
  apprise left running.
- The last resort's exit reads like a crash (exit 1, the stacks); the databases are then closed by the process's exit.
- At the longest deadline the config accepts (25 s), the 5 s margin reaches Docker's 30 s grace: Docker's kill may come
  first, without the stacks. The shipped deadline (10 s) leaves 15 s.
- On a node's first start, the dashboard's identifier is blank until the client's login returns.
- A forced stop during the databases' opening loses "Shutdown requested during the start"; "Forced shutdown." still
  shows.
- In the in-process tests, a stop past its deadline plus 5 s ends pytest with exit 1, the stacks shown only under `-s`.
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
| 80 | #TBD | `refactor/every-work-in-supervised-works` | the webui's watch and the notifier's works in it too | 494, 12 (350, 8) |
| 90 | | `docs/composition-top-down-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | (50, 4) |

- **10 blocks**, each measured by the workflow's commands against its parent branch, as its report states; the
  estimates are the spec's section 5. The lot at block 80's tip: 44 files, +1 989 / -1 454 outside `agents/` (`git
  diff --shortstat main...HEAD`, 2026-12-06).
- **Close to the 500-line bound**: blocks 10 (498), 30 (483), 60 (481), 70 (499) and 80 (494). A fix-back in any of
  them may pass it. No block passed a bound in its final state; block 30 first did (below).
- **Block 30 first measured 545 lines and 8 files** (commit `2181a7de`, never pushed). Of the two cuts the lead
  offered, the operator chose to move its clean stop test into a new block 25 ahead of it, rather than defer the
  backoff and the file judge's move to block 60. The spec was corrected in Act (`(Corrected: ...)` marks, commit
  `d0a0f193` on block 25's branch), reviewed twice more (passes 3 and 4) and approved again by the operator before
  blocks 25 and 30 resumed.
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

## The holistic review's findings, and their exits

To be written by the closing block.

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
| 60 | 10 moved tests over a stub returning `[]` (8 on their assertion, 2 in `_named`'s unpacking); `DownloadSteps`' new test by a mutation | |
| 70 | 4 moved tests over a stub building no tracking (`At index 1 diff: "search 'keroro' amuled ed2k" != 'download tracking amuled'`); five wiring tests | |
| 80 | 7 tests over a stub with the new signature building neither the watch nor the notifier's works: the start order (`At index 0 diff: 'status reading amuled' != 'webui thread watch'`, three cases), the notifier's works' time limit (`assert [] == [('notificati...seconds=305))]`), a hanging service (`assert [] == [(<Audience.O...ode_id='n1'))]`), the bugs a minute apart (`(0, [30, 30]) == (50, [5, 5])`), the one service's alert (`assert [] == [WorkBugsAler...node_id='n1')]`); checked again on the final layout | the wiring tests unchanged |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader opens the crawl's run | `no-exit-stack-in-composition` and its tests; `git grep -n -E 'AsyncExitStack\|enter_async_context\|push_async_callback\|stack\.callback' -- packages/crawler/src/p2pwatch/composition` empty (block 80's tip, 2026-12-06); that no other function enters a resource, read in review |
| A reader looks for what the crawler runs | `git grep -n 'SupervisedWork(' -- packages/crawler/src`: 7 lines, all in `supervised_works.py` (block 80's tip, 2026-12-06); `test_supervised_works.py::test_the_works_over_a_client_track_its_downloads_on_a_node_that_downloads_alone` asserts the start order |
| Code calls the aMule client outside its `async with` | `test_amule_api_client.py::test_a_call_on_a_client_never_entered_is_a_bug_asking_nothing`; `open` and `close` gone, mypy refusing them |
| A close blocks the process after the shutdown is requested | `test_crawler_composition_shutdown_bound.py::test_a_main_thread_held_once_armed_exits_1_past_the_margin_with_every_thread_s_stack` |
| A second close hangs after the deadline cut the first | `::test_an_exit_hanging_once_the_deadline_cut_another_exits_1_past_the_margin` |
| The deadline runs out before the closes, then the logout hangs | `::test_an_exit_hanging_once_the_deadline_cut_the_body_exits_1_past_the_margin` |
| A stop whose closes end in time | `::test_a_body_ending_in_time_runs_on_past_the_margin`, `::test_a_deadline_cutting_one_exit_the_others_closing_in_time_runs_on_past_the_margin` |
| `docker compose stop` on the node | `test_compose_smoke.py::test_a_compose_stop_of_the_core_exits_0_before_its_deadline` |
| The same, `ed2k` frozen | `::test_a_compose_stop_with_ed2k_frozen_exits_0_once_the_deadline_cuts_the_logout` |
| The webui's restart | `::test_the_webui_s_restart_exits_the_core_0_before_its_deadline` |

## What must not change

| Check | Result |
|---|---|
| The crawl as the wiring tests drive it | `git diff main -- packages/crawler/tests/composition/test_crawler_composition_wiring.py` empty at block 80's tip, its tests passing (2026-12-06) |
| The order the resources open and close in | the statement, read in review |
| A deadline cutting a logout amuled never answers | `test_crawler_composition_wiring.py::test_the_shutdown_deadline_spares_the_run_then_cuts_a_logout_amuled_never_answers` |
| The loop watchdog's exit | `test_faulthandler_exit_timer.py::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack` |
| Docker's grace | `test_crawler_composition_stop_grace.py`, unchanged |
| The clean stop's lines | `test_crawler_composition_clean_stop.py::test_a_clean_stop_writes_its_three_lines_on_stderr_in_order`; the first line, `test_posix_process.py`; the deadline's, `test_argparse_command_line.py` |

## The lot's counts

- **Fix-backs, cascaded rebases and re-triggered runs: none so far** beyond the insertion of block 25 (the lead's
  notes, at block 80's pull request).
- **The stack re-initialised locally twice to insert block 25**: `gh stack unstack --local`, then `gh stack init` of
  every branch; `gh stack submit` then appended the new pull requests to the GitHub stack (#893) with no GitHub
  unstack needed. The lead rebased block 30 onto block 25, cleanly, the clean stop's test file being byte-identical.
- **The spec's review**: pass 3 found the clean stop test flaky (12 failures in 20 runs on block 20's tree: the
  amuleapi fake server handled a search's `POST` cut by the shutdown as an empty body) and the stop's first line false
  on `main` ("finishing in-flight searches" while the supervisor cancels every work), a class 2 defect the operator
  chose to fix in block 25.
- **The operator's choices**: the spec (2026-12-05); block 25 inserted rather than the backoff's move deferred, and the
  first line reworded there (2026-12-06).
- **Runs**: to be listed by the closing block (`gh run list --commit` at each tip).

## For lot 7 (the operator pages)

- The last-resort exit: a stop held 5 s past `shutdown_deadline_seconds` exits 1 with every thread's stack on stderr;
  Docker starts the node again when the stop came from the webui's restart. No page outside `docs/contributing/`
  tells it (the spec's adjacent item).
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
- **`exit_after` leaves a flag `cancel()` does not clear**: the beats of a loop context still open would no longer
  push the timer; the lifecycle's loop context always closes inside the bound, before its cancel (20).
- **The local hook refuses a shell command holding a long dash**, a grep pattern included (30).
- **`FakeHangingNotifier` and `FakeNotifier(hanging=...)` now both hang a send** (80): the first could go, its one
  user (`test_notification_sender.py`) taking the second.

## Not validated

- **The integration suites outside `compose_integration`**: blocks 50 to 80 changed no request, no stop and no
  resource; block 10 ran `api_integration`, `download_integration` and `orchestration_integration` against a
  throwaway amuled.
- **`compose_integration` under Docker Desktop at each block**: blocks 10, 30, 40 and 80 ran it locally (18, 18, 21
  and 21 passed, the completion test included; block 80's in 4 min 46 s at `1771912a`, 2026-12-06); blocks 20, 25,
  50, 60 and 70 left it to CI.
- **The stops' timings on CI's runners** (40).
- **The last resort's exit on a running node**, beyond the subprocess tests and block 40's red checks by hand.

## `BACKLOG.md`

To be reconciled by the closing block. The spec names no adjacent item this lot closes; lot 7's entry is to tell the
last resort's exit.

## Friction

- **The bound**: five of nine blocks within 20 lines of 500; block 30 passed it and cost an inserted block, a spec
  correction and two review passes.
- **Serena's index**, stale after edits made outside it, in every block that deleted a symbol.
- **Background waits** that did not wake their teammate (30, 40).

## Next step

The holistic review over `git diff origin/main...origin/refactor/every-work-in-supervised-works`, then the closing
block (90). Then the operator reads and merges the stack, rebased onto `main` if it moved. The lot changes what the
image ships; a release is the operator's decision, v5 planned after lots 5 to 7. Then lot 5, the webui.
