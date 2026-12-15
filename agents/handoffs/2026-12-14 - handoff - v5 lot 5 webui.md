# Handoff: v5 lot 5, the webui (tier Spec)

Drafted in block 50 from the block reports (#967, #968, #970 to #973, the collapsed "Block report" of each pull request
body), corrected in the closing blocks 60 and 70 with the holistic review's findings and their exits.
Spec: `agents/specs/2026-12-14-v5-lot-5-webui.md`, decisions D1 to D8, settled with the operator on 2026-12-14; it
implements D14 to D16 of the umbrella `agents/specs/2026-11-04-v5-release-readiness.md` and replaces the decisions its
section 6 lists. The lot's base is `main` at `8a9e41ab`, which `origin/main` still is (2026-12-15).

## Current state

- **The stack is open**, stack #969: #967 (10), #968 (20), #970 (25), #971 (30), #972 (40), #973 (50), #974 (60), then
  the closing block 70, which holds this handoff. Runs (`gh run list --branch <head>`, 2026-12-15), each `success`:
  `49390635013` at `5b644520`, `49392138852` at `0d7cee56`, `49394425862` at `827f0b89`, `49402431040` at `88cad653`
  (block 30's first run, `49399867152` at `e39a20bd`, cancelled by the push of the change below), `49412242765` at
  `a252be53`, `49522095606` at `80dcd749`; #974's, `49646962480` at `04e0d6a1`, was running when this was written.
- **Each page reads on two connections of its own, in Starlette's thread pool** (D1, block 10): the eight reading
  pages are `def`, each opening `WebuiReadsScope.open_reads()` (an abstract class of the webui adapter, implemented by
  `ProcessComposer`) and closing both connections with its request. `/health`, `/metrics`, the controls and the
  console stay `async` on the loop. `ReadingComposer` lives as long as a page's request; the pieces that outlive it
  (the console's service, the metrics and health services, the app) moved to `ProcessComposer`. A database the webui
  cannot read answers `500` on each page while `/health` answers; the webui's thread no longer ends on it.
- **The console's inputs** (D2, block 20): `SqliteSqlExecutor` sets `SQLITE_LIMIT_ATTACHED` to 0 on its connection,
  which refuses `ATTACH` and `VACUUM INTO` by name and creates no file; a form not in UTF-8, a raw byte or a `%`
  escape, answers `400` on `/console` and `/console.csv`.
- **The page number** (D2, block 25): `page_to_read`, beside `PAGE_SIZE` in `application/services/paging.py`, reads a
  page past SQLite's 64-bit offset as page 1 in the four paged services; each response model carries the page it
  read, from which the webui builds its navigation and interval links.
- **The operator's actions on a download** (D3, blocks 30 to 50): a click records a `DownloadAction(file_id, kind)` in
  `AsyncioDownloadActionStore`, built by the process's composer and read by the crawl's, which wakes the download
  round at once. `DownloadActionApplier` applies `retry` and `abandon` before the round's snapshot, since they change
  rows alone, and asks the client for each `resume` after it (step 3c, after the cancel). An action a store failure,
  an unreachable aMule or a refused resume leaves pending waits for the next round; the wait returns only if an action
  was recorded since its previous return, so a pending action never spins the cycle.
- **"Retry"** (D4, blocks 30 and 40) on a row abandoned, or failed as `rejected` or `lost` (`can_retry`): the round
  removes the row (`TrackedDownloadWriter.set_untracked`), so the same round queues the file again if its latest
  decision is still `download` and the decider admits it. The disk floor does not apply to a candidate aMule already
  lists, such as an abandoned file whose cancel it refused (`decide_download`'s `already_listed`, block 60): that
  download has started, so refusing it would free nothing and lose its tracking.
- **"Abandon"** (D5, D8, block 40) on a queued or downloading row (`can_abandon`), confirmed by a second click naming
  the bytes received ("Confirm: aMule deletes the 700.0 MiB received"): the row becomes `abandoned`, a terminal state
  the tracker leaves alone; each round then cancels (`DELETE /downloads/{hash}`) every abandoned file aMule still
  lists, but one listed completed, which completes. The Node page shows each download's bytes received
  (`TrackedDownload.bytes_done`) of its size (`CatalogFileReader.read_file_sizes`), in MiB to one decimal
  (`size_in_mib`), a `·` where either is unknown.
- **`stopped` read as it is, and "Resume"** (D6, block 50): `WaitingReason.STOPPED`, which the mapper now reads from
  amuleapi's `stopped`, no longer `paused`. "Resume" on a downloading row waiting `stopped` or `paused`
  (`can_resume`): the first round that reaches aMule sends `PATCH /downloads/{hash}` `{"action": "resume"}`
  (`DownloadClient.resume`, a `404` absorbed), `local.db` unchanged by the click, the round following what aMule
  lists next.
- **On a node whose download is off**, the Node page offers no control (`NodeDescription.download_enabled`, the
  operator's decision on block 30's question).

## The holistic review's findings and their exits

`.reviews/v5-lot5-holistic.md`, over `git diff origin/main...origin/feat/resume-a-stopped-download` at `80dcd749`:
0 CRITICAL, 2 MAJOR, 7 MINOR. Each is fixed in the closing blocks, 60 for the code and 70 for `docs/contributing/`, but
the sixth, written for lot 7; none refused.

| # | Severity | Finding | Exit |
|---|---|---|---|
| 1 | MAJOR | a "Retry" on an abandoned file aMule still lists counted its bytes twice: near the floor it was refused, its row gone | fixed in 60, the operator's decision of 2026-12-15 ("b ok"): the disk floor does not apply to a candidate aMule already lists, nor is its size added to the outstanding bytes |
| 2 | MAJOR | the store's wake from another thread held by no test, nor its model's, `AsyncioShutdownRequestStore` | fixed: each wait runs on a loop of its own, in debug mode, in another thread (`tests/support/wait_on_another_thread.py`) |
| 3 | MINOR | nothing proved that the composer arms the last-resort exit with its delay | fixed: the restart's test reads the timer set, 15.0 s, `exit=True` |
| 4 | MINOR | a refused resume logged `file id <uuid5>` | fixed: `file=<native_id>` |
| 5 | MINOR | `architecture.md`'s section 7 and its two rows without the controls | fixed |
| 6 | MINOR | the operator's pages understate what port 8080 allows | their lines listed in the spec's section 6 for lot 7, the two warnings first |
| 7 | MINOR | an unrequested guard for a file of another network in `AmuleApiClient` | deleted with its test |
| 8 | MINOR | texts the lot made stale | reworded, `docs/contributing/testing.md`'s in 70 |
| 9 | MINOR | comments ending on "(lot 5, ...)" | parentheses dropped |

- **Finding 2 departs from the report's suggestion**, `set_debug(True)` on the test's own loop: with the mutation, the
  test failed, then its end hung for ever (30 min, stopped by hand), the refused wake having stranded the waiting
  task. On a loop of its own in a daemon thread, the same mutation fails in 0.24 s.
- **The lead's three checks, answered by the review**:
  - **The last resort's arming** (block 10's moved restart test): the lot lost an assertion, not a proof. The
    service's half and the route's stayed proved; what joins them, the composer, was proved neither at the tip nor on
    `main`: finding 3.
  - **The two red steps that were not assertions** (the page on an unreadable database, `ConnectError`; the action
    ending the wait, `TimeoutError`): both hold, each failure was the missing behaviour itself.
  - **The choices of blocks 40 and 50** (the cancel as step 3b, the resume as step 3c, a refusal leaving the round
    done, a store failure on the resume's row going up to the cycle, one adapter call for both): each holds.

## `BACKLOG.md`

Reconciled in block 70 with the wording the operator agreed to ("ça me va", 2026-12-15): the lot 5 sub-entry deleted;
lot 7's corrected, the port 8080 warnings first; four entries added, the file page's history grouped (D7), p2pwatch's
downloads in a category of their own, the abandon confirmed in JavaScript, the usual web protections after OWASP.

## The operator's decisions during Act

- **Block 10, the test through "a connector whose read-write openings raise"** (appendix B): a test-only subclass of
  `ProcessComposer` overriding `connector` with a test-only subclass of `SqliteDatabaseConnector`, the spec's option
  ("Ce qui était dans la spec me semble mieux"; `5b644520`).
- **Block 30, no control on a node whose download is off** ("Ok pour les masquer"): written into the spec by the lead
  (`86004bec`, the lines marked "(Corrected: ...)"), implemented in block 30 (`88cad653`) after its pull request had
  opened, while it was the top of the stack. A POST sent by hand on such a node is still recorded and never applied,
  an accepted limit of section 6.
- **Block 50 past the line bound too**, 751 lines ("Ok", 2026-12-15; `adeae812`, the spec's row corrected).
- **At Wrap, the disk floor and a candidate aMule already lists** (2026-12-15, the spec's lines marked "(Corrected:
  ...)"): first counted for 0 bytes (`6ca2f903`), then, a probe showing that a disk already under its floor still
  refused it, exempted from the floor ("b ok", `02e10d01`).

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #967 | `fix/webui-pages-off-the-loop` | each page on connections of its own, in the thread pool; the spec | 670, 17 (630, 13) |
| 20 | #968 | `fix/webui-console-inputs` | the console's two statements, the form's encoding | 86, 4 (100, 5) |
| 25 | #970 | `fix/webui-page-number-bound` | the page number SQLite cannot offset, on the four pages | 195, 17 (250, 16) |
| 30 | #971 | `feat/retry-a-failed-download` | the actions' store, "Retry" on `rejected` and `lost`, no control with the download off | 1509, 40 (1085, 34) |
| 40 | #972 | `feat/abandon-a-download` | `abandoned`, the cancel at each round, "Retry" on it, the confirmation, the bytes received | 1311, 59 (960, 50) |
| 50 | #973 | `feat/resume-a-stopped-download` | `stopped` read as it is, "Resume" | 751, 32 (490, 28) |
| 60 | #974 | `docs/v5-lot-5-wrap` | closing: the review's fixes in the code | 283, 18 (260, 18) |
| 70 | (this one) | `docs/v5-lot-5-backlog-and-handoff` | closing: the review's fixes in `docs/contributing/`, `BACKLOG.md`, this handoff | 49, 3 (60, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5.
- **Past the bounds, each waived**: 10 (lines), 30 and 40 (both), 50 (files in section 5, lines in Act). Beyond their
  estimates: 30's end-to-end wiring test, the `downloads` row conversion moved to a module of its own
  (`tracked_download_read.py`, its own commit) and the fake tracked download store keeping waiting reasons and
  progress for the new contract cases; 40's end-to-end abandon, a cycle test per acceptance case and the 13 test
  files that construct a `TrackedDownload`, a `NodeDescription` or the app; 50's tests (545 of its 751 lines: the
  applier's 148, the cycle's 111, the webui's 71, the integration test 46, the contract 39), its code (196) near the
  estimate.
- **Adjacent defects fixed in place**:
  - **10**: `docs/contributing/architecture.md`'s three passages on a reading thread opening its connections at its
    start; the in-memory stores' docstrings ("the webui's thread", now "threads"); a comment in
    `UvicornServerThread._serve`.
  - **20**: a form whose `%` escapes are not UTF-8 ran the query with U+FFFD in place of the byte
    (`parse_qs(..., errors="strict")`); the executor's docstring counting "Three guardrails" over four.
  - **40**: the stale `_TERMINAL_STATES` comment, as the spec asks.
  - **50**: `docs/contributing/testing.md` said the `download_integration` suite runs one test, stale since 40; it
    now says three.
- **Adjacent defects asked**: none.
- **Departures and choices the spec leaves open, per block** (each as its report states it):
  - **10**: `test_reading_composer.py` tests `reads` through the use cases' response models, its health, metrics,
    console and restart tests moved to `test_process_composer.py` through `open_app`, the restart's no longer
    asserting the last resort armed; the slow page is the dashboard, held by `FakeHeldSummarizeCrawlUseCase`;
    `FakeWebuiReadsScope` in `tests/fakes/adapters/driven/`.
  - **20**: the `400` is Starlette's `HTTPException` from `_read_console_form`, in plain text.
  - **25**: `page_to_read` bounds from above only, `_page_number` still clamping to 1 from below; the target page
    unchanged.
  - **30**: `apply_pending_actions()` returns whether each action was taken, a store failure marking the round not
    done; a malformed `file_id_hex` answers `404` and calls nothing; the form in a new last column, "Control"; the
    `?done=` banners shared by the dashboard and the Node page; a retry clicked twice applied once, the second logged
    "not applied"; the crawl composer's wiring proved by the end-to-end test.
  - **40**: the cancel is "Step 3b", after the candidates and before the start; a refused cancel leaves the round
    done, so a cancel refused for good is a warning at each round, not a stall alert; `·` for each unknown value;
    the retry's banner says "removes the download"; `can_retry` admits `abandoned` whatever its failure reason; a
    cancel of a file of another network asks nothing (deleted in block 60); the contract also states the cancel on a
    client that does not answer.
  - **50**: the resume is "Step 3c", after the cancel and so after the tracker, `can_resume` reading the row as the
    round's listing left it; `apply_pending_actions` skips a resume, which stays pending for `resume_pending`; a
    refused resume stays pending and is tried again at each round ("refused then retried"), the round done; a store
    failure on the row's read goes up to the cycle, which logs it and goes on, the round not done, the resume pending;
    `AmuleApiClient.cancel` and `resume` share `_call_on_download` (a `404`: a file amuled does not hold; its case of
    another network deleted in block 60); the applier's log describes a row by its waiting reason too ("downloading
    waiting stopped"); the contract's "resumed" case reads a `stopped_download_client` fixture of its own, leaving the
    other cases' assertions as they were; `FakeTrackedDownloadStore` gains `fail_read_tracked_download`.
  - **60**: the tests of finding 2, not as the report suggested (above).
  - **The closing block split in two**: with `BACKLOG.md` it reached 20 files, past the strict bound; 60 keeps the code,
    70 the documents.

## The tests watched failing

| Block | Red steps, against | Passed at once, by their nature |
|---|---|---|
| 10 | the slow page with the pages still `async`: `E assert False` after 5.23 s; `open_reads` against a stub never leaving its readers: `DID NOT RAISE StoreError`; the connector whose read-write openings raise, `open_reads` switched to `connector.local(...)` then `connector.catalog(...)`: `AssertionError: local.db opened read-write`, then `catalog.db` | the unreadable database's test failed on the old behaviour itself (`httpx.ConnectError`), not an assertion; the wiring moves have no red step |
| 20 | `assert QueryAnswer(...) == QueryFailure(message='ATTACH and VACUUM INTO are not allowed: ...')`; the forms: `assert 500 == 400` (raw byte), `assert 200 == 400` (`%E9`) | |
| 25 | `page_to_read` stubbed `return page`: `184467440737095518 != 1`, the services' offset `4999999999999999999950 != 0`, the pages' `'<span>Page 1</span>' in ...`, the interval form's hidden `page` | |
| 30 | `can_retry` stubbed `False`; the store's contract against three stubs (`assert () == (...)`, `assert not True`, `assert False`); the tracked download contract's two new methods; the applier stubbed `return True`; the cycle ignoring its new arguments (`{a: FAILED} == {a: QUEUED}`, `TimeoutError` on the wake); the route redirecting without calling; the composer on a store of its own; the end-to-end retry `assert (303, False) == (303, True)` twice; the download-off flag through the service, the composer and the page, each `assert True is False` or `'<form' not in ...` | the contract's null cases; the negative page cases; the row conversion, a pure move |
| 40 | `can_retry` and `can_abandon` stubbed; the readers' `bytes_done` stubbed `None`; the client's `cancel` stubbed `pass` (`Left contains one more item`, `DID NOT RAISE ...`), both `409` codes `ApiUnreachableError is ApiRejectedError`; the service; the applier's `ABANDON` arm and `cancel_abandoned` stubbed; the tracker; the cycle not calling the cancel; `read_file_sizes` stubbed `{}`; `size_in_mib` `'' == '700.0 MiB'`; the page and route (`assert 0 == 1`, `KeyError: 'location'`, `assert 200 == 404`) | the contract's `set_state` to `abandoned`; an abandoned file listed completed completes; a retry of an abandoned row queues it; the composition tests, written after the wiring, the process composer's red on a mutation (`assert (303, ()) == (303, (DownloadAction(... ABANDON),))`); the integration test, after the code |
| 50 | the mapper: `assert <WaitingReason.PAUSED: 'paused'> is <WaitingReason.STOPPED: 'stopped'>`; the contract on both clients, `resume` stubbed `pass`: `assert (FileKey(...), True) == (FileKey(...), False)`, `DID NOT RAISE ClientUnreachableError`, `DID NOT RAISE DownloadRejectedError`; `can_resume` stubbed `False`: `assert False is (DOWNLOADING is DOWNLOADING and PAUSED in {...})`; the service stubbed `pass`: `assert () == (DownloadAction(... RESUME),)`; the applier's `resume_pending` stubbed `pass`, 7 cases: `assert ([], (DownloadAction(... RESUME),)) == ([FileKey(...)], ())` and the not-applied ones on the action left pending; the cycle without its step, 4 cases: `(STOPPED, []) == (STOPPED, [FileKey(...)])`, `[] == [FileKey(...)]`, `assert not True` twice; the page and route stubs: the form absent, `(303, '/node') == (303, '/node?done=resumed')`, `(303, []) == (404, [])` | the contract's resume of a file the client does not know; no "Resume" on a row the rule refuses, nor on a node whose download is off; the process composer's test, written after the wiring, red on a mutation (`assert (303, ()) == (303, (DownloadAction(... RESUME),))`); the integration test, after the code, red when the client's resume is a no-op (`'stopped' != 'downloading'`) |
| 60 | the floor, `already_listed` taken and ignored: the policy `SKIP_DISK_CAP is DOWNLOAD`, the decider `{} == {a: QUEUED}`, the cycle (abandoned, its cancel refused, retried below the floor) `{} == {a: QUEUED}`; a listed candidate's size counted twice: the decider `{b: QUEUED} == {a: QUEUED, b: QUEUED}`; the refused resume's line `'resume of file id 8a42...' != 'resume of file=aaaa...'`. Tests of code already right, red on a mutation: `set()` in place of `call_soon_threadsafe(...)` in both stores, `RuntimeError: Non-thread-safe operation invoked on an event loop other than the current one`; the composer's delay at 365 days, `[(31536000.0, True)] == [(15.0, True)]` | a listed candidate whose target is complete is refused: the rule precedes the floor |

## Appendix B, where each row is held

| Row | Held by |
|---|---|
| A slow page | block 10's test (`/health`, `/metrics`, `/node` under 1 s while a page waits up to 5 s) |
| Connections closed | block 10's composition tests, a read that raises included |
| The controls | blocks 30 to 50's tests; `download_integration`: 40's cancel and link added again (`[True, False, True, False]`, `DELETE` statuses `[204, 204, 404]`), 50's stop then resume (listed `stopped`, read `STOPPED`, resumed, listed `downloading`); on the operator's node at rc, not yet |
| The inputs | blocks 20's and 25's tests; 25's probe through `ProcessComposer.open_app()` on a fresh v5 pair: `500` at `0d7cee56`, `200` and "Page 1" at `827f0b89` |
| What must not change | each block's changed assertions (below); block 10's test through the connector whose read-write openings raise |

- **`download_integration`, block 50** (2026-12-15): a fresh amuled on port 14711, image
  `ghcr.io/mission-titar/p2pwatch-amule:latest` (`858930592558`, the C2 probe's, the tree's `AMULE_COMMIT`
  `0db738ed`, the Dockerfile unchanged since 2026-11-06): `3 passed, 3464 deselected in 2.91s`. Block 40's run: `2
  passed` on the same image.

## What must not change

- **Changed assertions in existing tests**, per block:
  - **10**: `test_reading_composer.py` through response models, its page tests moved (above).
  - **25**: every response model's construction gains `page=1`, the three tests rendering page 2 give `page=2`; the
    services' "a page starts after..." tests add an assertion on the page read.
  - **30**: `NodeDescription` and `DescribeNodeService` constructions gain `download_enabled=True`.
  - **40**: `bytes_done` in the `TrackedDownload`s the two contracts and `test_tracked_download_read.py` expect; the
    retry's banner text; the "no retry" page test checks `/retry` absent, no longer `<form`; the download-off test
    also covers a downloading row; the applier's retry test parametrized with `abandoned`; `size_bytes_by_file={}`
    and `catalog_file_reader` in the constructions; block 30's end-to-end test reading its config from a shared
    helper.
  - **50**: the mapper's `stopped` row, `PAUSED` to `STOPPED` (D6); the download-off page test's downloading case now
    waits `stopped`, so it covers "Resume" too; the applier tests' `_track` records each row seen with its waiting
    reason (`None` for the existing cases, whose log lines are unchanged).
  - **60**: the refused resume's log line; the two stores' tests of a wake from another thread, on a loop of its own;
    the restart's test also reads the last resort set; `test_policy.py`'s direct call gains `already_listed=False`.
- **The operator's surfaces**: the Node page's "Received" and "Control" columns, the three controls and their
  banners, the state `abandoned` and the waiting reason `stopped` in `local.db`, the console's refusals and `400`;
  no route's URL changed. `docs/` is lot 7's, `docs/contributing/` aside: `docs/operate.md` still lists `paused`
  without `stopped`, and `docs/troubleshooting.md` its two hand edits of `local.db` (section 6, "Adjacent backlog
  items").

## The lot's counts

- **Fixes made to a lower block: none.** Block 30's change for the download off (`88cad653`) was made while 30 was the
  top of the stack (`git reflog`: `feat/abandon-a-download` was created from it); the review's findings are fixed in
  the closing blocks.
- **Cascaded rebases: none.** Block 60's top commits were rewritten before their first push, when the closing block was
  split.
- **Runs re-triggered: one**, block 30's first run cancelled by that change's push (`49399867152`), for eight blocks.
- **No body called unreadable** so far: the operator has not read the stack yet.

## Pitfalls learned

- **httpx's ASGI transport runs a `def` page in the pool too** (10): a test cannot serve pages on connections opened
  on its own thread, which `check_same_thread` refuses. It raises the app's exception by default (25):
  `raise_app_exceptions=False` shows the `500` a browser gets.
- **uvicorn closes a kept-alive connection after a request whose app raised** (10): a client reusing it gets
  `httpx.ReadError`.
- **`LockedCachedProperty`'s lock is one per class attribute** (10): concurrent pages building their own
  `ReadingComposer` take it in turn, only while its constructors run, which do no I/O.
- **`setlimit` belongs on the console's own connection** (20), never in the connector's `reader`, which every page's
  reads open too.
- **`FakeTrackedDownloadStore.set_untracked` must forget every field** (30), or a file queued again reads its old
  failure reason.
- **The cycle's wait takes more than 5 loop turns to return and cancel its other tasks** (30): a check that it has
  not returned needs about 20.
- **`StorageRefusal.FULL` does not refuse a `DELETE`** (30): the contract has no refusal case for `set_untracked`.
- **`FakeDownloadClient.cancel` and `resume` rewrite the snapshots still to come** (40, 50), as the port promises: a
  test keeping `client.cancelled` or `client.resumed` across rounds copies it (`[*client.resumed]`).
- **In `test_download_cycle.py`, `fail_tracked_states_read=3` is the cancel's read** (40): the tracker reads twice
  before it, so a reordering of the steps moves it.
- **`FakeAmuleApi` answers `DELETE` by the row's status** (40), after amuleapi's `REFERENCE.md`; a real amuled's `409`s
  were not reproduced. Its `PATCH` (50) asserts the one body the adapter sends, `{"action": "resume"}`.
- **amuleapi lists a resumed file at once** (50): the integration test reads `downloading` right after the `PATCH`, as
  40's read a cancelled file gone right after the `DELETE`.
- **mypy narrows `action.kind` after `if action.kind is DownloadActionKind.RESUME: continue`** (50), which lets
  `_apply` take a `Literal` of the two row actions and keep its `assert_never`.
- **A wake refused by asyncio's debug mode strands the task that waits** (60): its future is done, its callbacks lost,
  so no cancel ends it, and pytest-asyncio's teardown waits for it for ever.
- **`asyncio.to_thread` hides a wake that is not thread-safe** (60): its own completion wakes the loop.
- **The gate's coverage counts `tests/` too** (60): a branch of a test helper that no test takes fails it.
- **Serena's `find_implementations` gave `[]` on `DownloadClient`** (50), where `find_referencing_symbols` listed
  both implementations.

## Not validated

- **A slow page on a real node**, and anyio's 40-thread limit under load (10): the test holds a stub over httpx's
  ASGI transport, at most three requests at once.
- **The controls on a real node**: appendix B's row abandoned then retried at rc, on the operator's node, stopped
  until v5.
- **A real amuled refusing a cancel with `409`** while it hashes or completes (40): read in amuleapi's reference and
  sources, answered by `FakeAmuleApi` alone; the retry of a file it still lists after that refusal (60) is scripted in
  `FakeDownloadClient`. **Nor a real amuled refusing a resume** (50): the contract's refusal goes through a `400
  amuled_rejected` override.
- **A failed completion resumed through the crawler** (50): C3's probe alone, an accepted limit of section 6; nor a
  file in error resumed, read in aMule's sources only (C4), nor a paused file resumed by a real amuled (the
  integration test stops the file).

## Next step

The operator reads the stack, #967 to this block's pull request. The lead then rebases it onto the current `main`
(`gh stack rebase`, `gh stack push`) and waits for every run to be green again, and the operator merges with
`gh stack merge --rebase`. Then lot 6, the release chain, and lot 7, the migration guide and the docs, whose entry in
`BACKLOG.md` points at what this lot leaves it. A release is the operator's decision, v5 planned after both.
