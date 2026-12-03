# Handoff: v5 lot 4c, what the operator sees of health (tier Spec)

Drafted by block 170's teammate from the block reports (#845, #846, #848 to #866, the collapsed "Block report" of
each pull request body) and the lead's notes for the closing block; corrected by the closing block (180) with the
holistic review; block 190, on top, renamed the watchdog's method for the operator's review of #860. Spec:
`agents/specs/2026-11-25-v5-lot-4c-what-the-operator-sees.md`, decisions D35 to D47, which replace every lot 4c part
of `agents/specs/2026-11-09-v5-fault-isolation.md` (its D16 and D17 included).

## Current state

- **The alert is the one thing the operator reads of health** (D35). It comes from a health rule of an external
  dependency, from a watched function that stopped progressing (a stall), or from an object the supervisor left
  unrepaired. Every alert opens and ends through `NodeHealth` (`open_alert`, `end_alert(about=...)`), which dispatches
  its event and keeps the open ones by `HealthAlert.about` (`client amuled, unreachable`, `client amuled`, `the crawl on
  amuled kad, stall`): opening one already open, or ending one not open, does nothing. `record` opens its rule's alert
  when the rule turns failing and ends it when it turns healthy; `HealthTransition.alert_event` is gone.
- **Every alert is two lines** (D39): `RelayedLogLine.detail`, a fixed text chosen in the observability policy, what
  the outage costs (`impact: no search, no download`) or where its cause may lie (`cause: see the other alerts or the
  log`). The log joins it to the first line with `: `, apprise writes it under it; the outbox saves it in its JSON and
  reads an entry saved before it back with none.
- **Every rule alerts and ends, by type** (D36): `rules: Mapping[HealthRule, HealthAlert]` and
  `HealthAlert.when_healthy_again: Event`, held by `test_external_dependency.py`'s `# type: ignore` lines under
  `warn_unused_ignores`. `searches failed` alerts at the third refusal in a row (`amuled ed2k: the network refuses our
  searches`, `impact: no search on ed2k`, its end `... accepts our searches again`); the disk's alert ends (`download
  disk above its floor again`); `connected to no network` is removed, the client keeping `unreachable` and `password
  refused`.
- **A notification service refusing our sends is alerted through the others** (D37): `discord community refuses our
  notifications`, `impact: the notifications sent to it are lost`, its end `... accepts our notifications again`, both
  left for every service of the operations audience but the refusing one (`ObservabilityPlan.skipped_service_name`,
  compared as `str(service)` with the event's text, the events module unable to import `NotificationService`). With
  the deploy template's single operations service, its own refusals reach the log alone.
- **The stalls** (D38): `FunctionProgress`, built once per client beside its dependencies, keeps each
  `WatchedFunction`'s latest progress on the monotonic clock; `StallWatch`, one more work per client (`stall watch
  amuled`, no function, the margin as its time limit), looks every minute and alerts after `STALL_AFTER`, 15 minutes
  from the latest progress or the watch's start, which its first look sets (`FunctionProgress.start_watching`, a
  reading moving nothing). `WatchedFunction` is `WatchedCrawl | WatchedDownloads`. A Kad or eD2k search progresses
  once a file of its answer is recorded, or its answer held no result, one whose every result the client could not
  read being no progress (`Cataloguer.catalog` returns the rows written, `None` once a `StoreError` was absorbed;
  `SearchWorker.search` returns whether it progressed); the downloads on a client progress once a round ends with
  every step done, a candidate skipped or deferred included (`DownloadTracker` returns whether its writes passed).
  Texts: `search stalled on amuled kad for 15 min` / `downloads stalled on amuled for 15 min`, `cause: see the other
  alerts or the log`, ends `search on amuled kad moving again` / `downloads on amuled moving again`.
- **The open alerts are published** (D41, D42): `NodeHealth` stamps each opening on its `WallClock` (`OpenAlert`, the
  alert and its `opened_at`, the first opening's kept) and sets them whole in `InMemoryOpenAlertStore` at each change,
  which the webui's thread reads without a lock. The store has no fake, and `.claude/CLAUDE.md` gained the rule "a
  store in memory has no fake".
- **The Node page lists them** (`DescribeNode`): each in its two lines, taken from the policy's plan of its opening
  event, since when in UTC ISO to the microsecond; `No alert open.` otherwise.
- **`/health` answers 503 while an object is left unrepaired** (D42): `DescribeHealth` keeps the alerts whose opening
  is `WorksStillFailing`, `{"status": "DOWN", "checks": [{"name": "client amuled", "status": "DOWN"}]}`; 200 `{"status":
  "UP", "checks": []}` under an outage, a stall or none.
- **`python -m p2pwatch health`** reads `http://127.0.0.1:<webui port>/health` within 2 s through a driving port, its
  use case `CheckHealth`, a driven port and `UrllibHealthEndpointClient`: exit 0 on 200, 1 otherwise, one warning line
  (`the webui answers /health with 503`, `the webui does not answer /health (timed out)`). `build_command_line` takes
  `webui_port`, which `crawl` binds and `health` asks.
- **Compose's healthcheck** runs it (`interval: 30s`, `timeout: 3s`, `retries: 3`, `start_period: 30m`,
  `start_interval: 30s`), a gate test holding compose's timeout above the command's 2 s. Docker restarts nothing on
  `unhealthy`: the state is for `docker compose ps`. The smoke stack checks every 5 s and waits for `healthy`; its
  dashboard probe is the crawler's "started" signal.
- **The loop watchdog** (D43): `LoopWatchdog.exit_if_the_loop_freezes()`, a context manager `CrawlerLifecycle.run`
  holds around its whole run, after the composition opened and migrated both databases. `FaulthandlerLoopWatchdog`
  sets `faulthandler.dump_traceback_later(300 s, exit=True)` again every 10 s from a `loop.call_later` chain: a loop
  frozen 5 minutes, the time limits' margin, writes every thread's stack to stderr and exits 1, and
  `restart: unless-stopped` starts the crawler again.
- **A database the start cannot open or migrate refuses it in one line** (D45): `SqliteDatabaseOpener.open` turns any
  `PersistenceError` into `RefusedDatabaseError` (a `StoreError`, its reason then its path, the original chained); the
  command line prints `Database refused, refusing to start: file is not a database (/data/catalog.db)`, the trace at
  debug level. The merge keeps `cannot open output <file>: <reason>`.
- **The startup reevaluation runs at every start, file by file** (D46): an expected error skips the file in one line,
  a bug skips it with its trace the first time; a scan that raises ends the pass, the files left counted skipped. Every
  pass sends `ReevaluationReported` to the operations audience: `Reevaluation: 2162 files judged, 29 decisions
  changed`, or `Reevaluation: 2159 of 2162 files judged, 29 decisions changed, 3 skipped (their decisions may be
  stale)`. The policy fingerprint is gone (its ports, `SqlitePolicyFingerprintStore`, the config's computation,
  `LoadedDocument.content`); `local.db` migration `0018`, `copy-before`, drops `reevaluation_state`. A pass on an
  unchanged policy writes nothing.
- **A download amuled rejects is notified once** (D40): `DownloadRejected`, dispatched by the starter right after it
  marks the download failed, ``download rejected by amuled: `Keroro 062.avi` (POST /downloads refused the link:
  invalid link)``, a warning with no second line, its filename a Markdown code span (`code_span`, in the policy,
  which the community notifications share).
- **`p2pwatch_crawler_up` is removed** (D44): it was set to 1 at "node online" and never to 0.
- **The open alerts and the progress start from nothing at each start** (D47).

## Accepted limits

The spec's section 6, each reached by this lot:

- One outage can send several alerts, up to four for amuled unreachable (its own at 2 min, a stall per function at 15).
- A stall is seen after 15 minutes, and a stall is whole: one keyword failing while the other completes, or the source
  points refused, stall nothing; a bug of its own leaves the object unrepaired, with that alert.
- A channel answering every search empty while connected stalls nothing.
- With the deploy template's single operations service, that service's refusals alert no one.
- A notifier's work that stops taking turns, without a bug, alerts no one.
- A refused start notifies no one, and a watchdog exit sends no alert; no alert survives a restart.
- A frozen webui loop is caught by Docker's healthcheck alone.
- `/health` can wait behind a page's database read until lot 5.
- A bug in the reevaluation logs one line per skipped file, at each start until it is fixed.
- The reevaluation's first read, the file count, still fails the start.

## What was built, block by block

| # | PR | Branch | Block | Lines, files |
|---|---|---|---|---|
| 10 | #845 | `feat/alert-second-line` | an alert's second line (the spec in its first commit) | 282, 19 |
| 20 | #846 | `feat/sends-failed-alert` | a service's refused sends alerted through the others | 253, 16 |
| 30 | #848 | `feat/searches-failed-alert` | `searches failed` alerting, `connected to no network` removed | 218, 12 |
| 40 | #849 | `refactor/every-rule-alerts` | every rule alerting and ending, by type; the disk's end; `about` | 172, 18 |
| 50 | #850 | `refactor/node-health-test-builder` | the tests' `NodeHealth` built by one helper | 77, 11 |
| 60 | #851 | `refactor/alerts-open-and-end-through-node-health` | the node's health opening and ending every alert | 163, 15 |
| 70 | #852 | `feat/health-endpoint` | the open alerts published, `/health` | 311, 18 |
| 80 | #853 | `feat/open-alerts-on-node-page` | the open alerts on the Node page | 165, 12 |
| 85 | #854 | `feat/open-alerts-since` | each open alert since when | 149, 19 |
| 90 | #855 | `feat/crawl-stall-alert` | the crawl's stall | 489, 16 |
| 95 | #856 | `feat/crawl-progress-on-recorded-files` | a search progressing only on a file recorded | 80, 6 |
| 100 | #857 | `feat/downloads-stall-alert` | the downloads' stall | 387, 19 |
| 110 | #858 | `feat/health-command` | `python -m p2pwatch health` | 359, 16 |
| 120 | #859 | `feat/compose-healthcheck` | compose's healthcheck; `.dockerignore` at any depth | 84, 8 |
| 130 | #860 | `feat/loop-watchdog` | the loop watchdog | 371, 13 |
| 140 | #861 | `fix/start-refusals-one-line` | one-line start refusals | 215, 14 |
| 150 | #862 | `feat/download-rejected-notification` | a rejected download notified | 119, 7 |
| 160 | #863 | `fix/reevaluation-per-file` | the reevaluation file by file, every pass notified | 405, 15 |
| 165 | #864 | `refactor/policy-fingerprint-removed` | every start reevaluating, the fingerprint's store removed | 343, 18 |
| 167 | #865 | `refactor/policy-fingerprint-computation-removed` | the fingerprint's computation and table removed | 192, 15 |
| 170 | #866 | `refactor/crawler-up-removed` | `p2pwatch_crawler_up` removed | 43, 11 |
| 180 | #867 | `docs/lot-4c-wrap` | closing block: the holistic findings fixed, this handoff, the spec's corrections, `BACKLOG.md` | 201, 26 |
| 190 | | `refactor/loop-watchdog-readable` | the watchdog's method and docstring readable, the operator's review of #860 | 15, 6 |

- **22 blocks, past the workflow's 19**, the operator's ceiling set on 2026-11-28 when block 95's cut took the lot to
  20; blocks 165 and 167's cut reached it. The lot as a whole, at `317487a1`: 149 files, +3 958 / -1 227 outside the
  dated directories (`git diff --shortstat origin/main...HEAD`, 2026-11-28). Every block before the closing one within
  both bounds; none flagged mechanical. The closing block measured 201 lines and 26 files against
  `refactor/crawler-up-removed` (2026-11-28), past the file bound: kept whole by the operator's decision
  (2026-11-28), one operation semantically, so that the lot stays at 22 blocks.
- **A 23rd block, 190**, allowed by the operator on 2026-12-03: a correction block on top for the operator's review of
  #860, in place of a fix-back in block 130, which would have re-triggered eight runs. 15 lines, 6 files against
  `docs/lot-4c-wrap` (2026-12-03).
- **Cut once built, by the lead**: 80 into 80 and 85 (22 files); 90 into 90 and 95 (564 lines); 165 into 165 and 167
  (535 lines, 31 files once inventoried). Each cut written as `(Corrected: ...)` in the spec.
- **Departures, per block** (each as its report states it, the lasting ones written `(Corrected: ...)` in the spec):
  - **10**: three test modules beyond the nine comparing an alert (apprise's rendering, the outbox's contract, an
    entry saved without `detail`); the glossary gains `detail`, and `architecture.md` §10 to §10.2 quote the two
    lines. One edit made by an inline Python heredoc, against the brief.
  - **20**: `notification_service_dependencies` takes the node id (four test callers change one line); the end skips
    the refusing service too; the events carry the service's name as text.
  - **30**: `test_node_health.py`'s rule without an alert builds a part of its own until block 40; the rule's domain
    and status watcher tests removed with it.
  - **40**: `about` read by `NodeHealth`'s log line in this block, else vulture fails; each factory derives it from its
    part's and rule's names; the type row in `test_external_dependency.py`.
  - **50**: 16 constructions in 12 files (block 20 added two), 15 through the helper, `test_node_health.py`'s direct.
  - **60**: `HealthTransition.alert_event` removed, its "healthy from its first checks" case moved to
    `test_node_health.py`; `end_alert` takes only `about`; no supervisor-level test of a second opening.
  - **70**: an unrepaired alert told by its opening's type, `WorksStillFailing`, `HealthAlert` gaining no field; the
    stall's 200 left to block 90; `tests/support/domain/health_alerts.py` shared; the umbrella's audit instrument
    (`agents/reference/2026-11-04-v5-audit-instruments/fault-isolation/test_fault_isolation.py:293`) expects the new
    body.
  - **80**: `No alert open.` with a period; `_open_alert_display`'s `case _` shows the log line alone for an opening
    that relays no `RelayedLogLine`, its reason written in the spec's block 80 by the closing block.
  - **85**: the shared test alerts became `OpenAlert` values; `architecture.md` left as block 80 wrote it, to stay
    under 20 files.
  - **90**: the `/health` stall case written in `test_app.py`; `crawler_composition.py`'s header lists the stall watch.
  - **95**: `catalog` returns the rows written or `None`, not a bool, so the search's `→ N verdict(s) changed` line,
    which `docs/troubleshooting.md:84` and `docs/troubleshooting-start.md:161,195` cite, keeps its count.
  - **100**: `WatchedFunction` a union of two frozen dataclasses, the downloads carrying no channel;
    `FakeTrackedDownloadStore.fail_tracked_states_read` added, `fail_tracked_states=True` never having guarded the
    tracker's re-read.
  - **110**: `build_command_line` takes `webui_port`, `WEBUI_PORT` public for `__main__`; one warning per failed check.
  - **120**: `HEALTH_TIMEOUT_SECONDS` public for the gate test; `/metrics` still probed in the smoke for its 200; the
    smoke's checks every 5 s; `architecture.md` §13 "Les healthchecks", `testing.md` §3.4.
  - **130**: `LoopWatchdog.armed()`, `exit_if_the_loop_freezes()` since block 190, a context manager;
    `FaulthandlerLoopWatchdog` takes faulthandler's two timer functions as callback Protocols, so its own tests run on
    the virtual loop; a third subprocess test (disarmed, then frozen); `ports-imports.yml` gains `contextlib`.
  - **140**: the subprocess acceptance test logs from `WARNING` up, since at the shipped `INFO` the version line
    precedes the refusal; it covers a `local.db` of random bytes too. The closing block runs it at `INFO`.
  - **150**: `DownloadRejected` carries the client's name and the node.
  - **160**: `ReevaluationSummary` moves to `events.py`; the notification's line replaces the reevaluator's closing
    lines; a scan's raise logged in one line.
  - **165**: cut in two; `reevaluate_if_policy_changed` renamed `reevaluate()`.
  - **167**: `LoadedDocument.content` and the test proving each policy file is read once removed with the computation.
  - **170**: none; the migration guide's metrics line names v4.1.0's `emule_crawler_up`, and the glossary's node
    metric example drops "the crawler up".
  - **180**: the reevaluation's progress line moves to `reevaluation` with the lines the review named, so that one
    pass reads one word; `code_span` lives in the policy, the notifier's `_code_name` removed; the `local.db` case of
    the start refusals opens beside a current catalog, a new one logging its 16 migration lines at `INFO` before the
    refusal; Serena's rename of `skipped_service` reached its declaration alone, the rest renamed by a word-bounded
    `sed` over `git grep -w`'s list; one edit by an inline `python3 -c`, against the brief (the fake's new
    parameter).
  - **190**: the docstring the operator agreed to reads `each ``beat``` for `every`, to hold 100 columns on two
    lines; `test_a_raise_in_the_armed_context_disarms_too` renamed `test_a_raise_out_of_the_context_disarms_too`, "arm"
    and "disarm" kept as the watchdog's own verbs (the fake's steps, the other tests' names).
- **Class 1**: block 40, `_alert_of` typed `HealthAlert`, a test rule mapped to `None` replaced, the disk's test
  expecting its end; 100, `download_cycle.py`'s header and
  `architecture.md` §10.2 (the stall watch serves no function either); 120, `.dockerignore`'s `*.db` patterns matched
  only at the context's root, so local builds copied `.e2e/` (7.9 GB), now `**/`-prefixed in their own commit; 140,
  the newer-than-the-code reason drops `, refusing to start (spec §3)`, three opener tests renamed; 180, the
  reevaluation's progress line on the glossary's word. None elsewhere.
- **Class 2 questions**: block 160, a refused write of the fingerprint after the pass still stopping the start: the
  operator judged the fingerprint itself the defect (state about `catalog.db` kept in `local.db`) and had it removed,
  blocks 165 and 167, D46 corrected (2026-11-28). None in the other blocks.
- **Blockers**: block 120, Docker Desktop's disk full (build cache 123.8 GB, 19.3 GB reclaimable): the operator decided
  that CI decides the compose smoke, no prune locally (2026-11-28); no block after it ran a Docker command.

## The holistic review's findings, and their exits

`lot4c-holistic` over `git diff origin/main...origin/refactor/crawler-up-removed` (base `840b4fbb`, top `72dfbad2`,
`.reviews/v5-lot4c-holistic.md`, gitignored): CRITICAL 0, MAJOR 1, MINOR 15. Every finding fixed in the lot, the
closing block, but one MINOR whose exit is a written reason (the `case _`).

| Finding | Exit |
|---|---|
| MAJOR: an answer whose every result is unreadable counted as progress, so an amuleapi drift stalled nothing | fixed: progress on a file recorded or on an answer with no result (the operator, 2026-11-28); `test_keyword_search.py`'s unreadable case; D38, block 95 and a section 4 row corrected |
| Five dated instruments broken by the lot | left as they are, each listed under "Not validated" with what it needs at the release candidate |
| Block 140's subprocess test at `WARNING` | fixed: run at the shipped `INFO`, the version line then the refusal; block 140's correction reworded |
| A network filename relayed as Markdown | fixed: `code_span` in the policy, shared with the community notifications; the hostile name in `test_policy.py`; appendix D corrected |
| No test with two alike operations services | fixed: `test_observability_dispatcher.py`, `ntfy operations 2` refusing, the alert left for `ntfy operations` alone |
| The second line's rendering on no rc row, the handoff contrary to the measure | fixed: "Not validated" corrected to the measure; an rc row, an alert on the operator's Discord in two lines; the separator unchanged |
| `start_interval` needs Docker Engine 25.0 | an rc row, the operator's engine version; an item for lot 7, the install page's prerequisites |
| `_open_alert_display`'s `case _` reached by no `src` | its reason written in the spec's block 80: making it unreachable by construction takes a union of the openings and a plan typed per opening, every alert's arm in the policy |
| The compose port test reading no compose | fixed: reads the container side of `ports` |
| `skipped_service` holding a name | fixed: `skipped_service_name` |
| `reevaluation` spelled three ways | fixed: the reevaluator's lines on `reevaluation`, its progress line included; `files_evaluated` untouched |
| `NodeHealth.end_alert`'s local `open_alert` | fixed: `ending`; the method's name stays the spec's |
| `FunctionProgress`'s origin set by its first reader | fixed: `start_watching`, called by the stall watch, a reading moving nothing; three tests |
| `architecture.md` §12's table | fixed: `stall_watch.py` among the works, `check_health.py` among the use cases |
| Three comments | fixed: the beat's 30, "(D40)" dropped, the health client's module docstring |
| The handoff's `docs/install.md:105` | fixed: 109 |

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | the policy's 34 alert comparisons, apprise's rendering, the outbox's contract on SQLite, an entry saved without `detail`, against `detail` a field with no reader | one wiring test failed on its own wait (`TimeoutError`), its SIGTERM armed on the exact log line |
| 20 | 6, against stub events, an empty plan, `node_id` unused | |
| 30 | 4, against stub events, the rule mapped to none, the client's rule still recorded | |
| 40 | the disk's end on the unchanged code, its text over an empty stub, `about=""` in 7 constructions; the type proven by mypy (`Unused "type: ignore" comment`) | the log line's reading of `about` proven by a mutation |
| 50 | none: no behaviour changed | |
| 60 | 5, against a no-op `open_alert` and `end_alert` | "ending one not open" passes once the drop exists, held by "ended again" |
| 70 | the store's contract, `NodeHealth`, `DescribeHealth`, `/health`, against no-ops and the old handler | the contract's "no alert before the first set" passes over stubs by nature |
| 80 | 4, against `open_alerts=()` and a blank row | "Unrepaired on the page" passed at once, proven by removing the store write |
| 85 | 5, against a stub instant (1970-01-01 UTC) and a blank `Since` | |
| 90 | the texts, `FunctionProgress`, `StallWatch`, `KeywordSearch`, the composition's rows, against stubs | Kad without contact and `/health` under a stall proven by breaking |
| 95 | 2, against the parent's progress on any completed search | an empty answer and one refused file proven by breaking |
| 100 | the texts, `StallWatch`, the skipping rounds, each failing step, the tracker's writes, the composition | a nominal round and the re-read refused alone proven by breaking |
| 110 | the adapter, `CheckHealth`, the command line's help and dispatch, the composition, against stubs | the logging and the `HTTPException` clause proven by breaking |
| 120 | the deploy layout (compose smoke suite, locally) before the healthcheck; `test_the_two_containers_work_together` before the smoke's | the gate's timeout test proven by setting compose's `timeout` to `2s` |
| 130 | 8, against `armed()` (`exit_if_the_loop_freezes()` since 190) yielding alone and the lifecycle not using it | the turning loop and the disarmed one proven by breaking |
| 140 | the subprocess test on `main`'s behaviour, the error's message, the command line, the opener's 19 sites, the merge | `issubclass(..., StoreError)` proven by changing the base |
| 150 | the plan, the starter over two rounds | "never a second" and the refused mark proven by breaking |
| 160 | the plan, the notifications, a refused write, a bug, a raising scan, the lifecycle's start | the bug test's first red a `ValueError` from its own unpacking, watched again on its assertion; five more proven by breaking |
| 165 | two starts on the same policy, against the fingerprint | the removal proven by the gate; a reevaluator skipping its pass fails 6 tests |
| 167 | the migration `0018`, `local.db`'s tables | the removals proven by the gate |
| 170 | 5, against the gauge present: `/metrics` after a real start, `CrawlerStarted`'s plan, the gauges' catalog, the 4.x fixtures less the removed series | four tests rewritten on another gauge, each proven by breaking what it protects |
| 180 | the unreadable answers (`assert [] == [RelayedLogLi...]`), the rejected filename as code and the hostile name, `FunctionProgress`'s start over a no-op stub (`840 s == 240 s`), the reevaluation's five texts | proven by breaking: the refusal at `INFO` (an extra `INFO` line), the alike services (a prefix comparison), compose's port (`8081`) |
| 190 | none: no behaviour changed, the gate holds the rename | |

## Section 4's rows, where each is held

| Row | Test |
|---|---|
| Kad's searches never complete for 15 min | `test_stall_watch.py::test_kad_searches_never_completing_alert_at_15_min_once_until_one_completes` |
| Every catalog write refused | `test_keyword_search.py::test_searches_whose_every_file_is_refused_stall_the_crawl_on_their_channel_at_15_min` |
| One file refused per search | `test_keyword_search.py::test_searches_answered_empty_or_recording_a_file_of_each_answer_stall_nothing[one-file-refused]` |
| Every result of each answer unreadable | `test_keyword_search.py::test_searches_whose_every_result_is_unreadable_stall_the_crawl_on_their_channel_at_15_min` |
| Kad without contact | `test_amule_client_works.py::test_kad_without_contact_alerts_off_its_network_its_searches_answered_empty_stalling_not` |
| amuled unreachable for 15 min | `test_amule_client_works.py::test_amuled_unreachable_alerts_at_2_min_and_stalls_each_channel_at_15_until_it_answers`, `::test_on_a_node_that_downloads_amuled_unreachable_stalls_its_downloads_too` |
| The client rebuilt during a stall | `test_amule_client_works.py::test_a_client_built_anew_during_a_stall_keeps_it_open_until_a_search_completes` |
| The download directory removed | `test_download_cycle.py::test_an_output_directory_removed_stalls_the_downloads_at_15_min` |
| A target complete, a candidate deferred | `test_download_cycle.py::test_rounds_skipping_or_deferring_their_candidate_stall_nothing` |
| Today's alerts, a second line each | `test_policy.py::test_plan_observability_maps_every_event` |
| The disk back above its floor | `test_download_decider.py::test_the_disk_alerts_once_per_dip_under_its_floor_and_ends_back_at_it` |
| eD2k refusing every search | `test_keyword_search.py::test_the_third_refused_search_in_a_row_alerts_and_the_ninth_that_ran_ends_it` |
| `connected to no network` removed | `test_status_watcher.py::test_no_channel_connected_fails_each_channel_and_nothing_of_the_client` |
| A community service refusing | `test_notification_sender.py::test_a_community_service_refusing_is_alerted_through_the_operations_one_then_ended` |
| Two operations services, one refusing | `test_notification_sender.py::test_two_operations_services_one_refusing_its_alert_is_left_for_the_other_alone`, `test_observability_dispatcher.py::test_two_alike_operations_services_the_second_refusing_alert_the_first_alone` |
| The one operations service refusing | `test_notification_sender.py::test_the_one_operations_service_refusing_every_send_is_alerted_in_the_log_alone` |
| A rule without an alert, an alert without an end | `test_external_dependency.py::test_the_type_refuses_a_rule_without_an_alert_and_an_alert_without_an_end` (mypy) |
| The Node page, amuled unreachable and Kad stalled | `test_describe_node.py::test_describing_the_node_returns_the_alerts_its_health_keeps_open_since_each_opened`, `test_app.py::test_node_page_lists_each_alert_open_in_its_two_lines_since_its_opening_in_utc` |
| The Node page, an object left unrepaired | `test_supervisor_restarts.py::test_a_client_left_unrepaired_keeps_its_alert_open_for_the_node_page` |
| The Node page, no alert open | `test_app.py::test_node_page_says_when_no_alert_is_open` |
| `/health`, an object left unrepaired | `test_app.py::test_health_is_503_naming_an_object_left_unrepaired` |
| `/health`, other alerts open, or none | `test_app.py::test_health_is_200_under_an_outage_or_a_stall_alert_alone`, `::test_health_is_200_with_no_alert_open` |
| `python -m p2pwatch health` | `test_urllib_health_endpoint_client.py` (200, another status, no status, refused, past the timeout), `test_argparse_command_line.py::test_health_checks_the_node_only_and_exits_zero_when_healthy` |
| The event loop blocked past the watchdog's timeout | `test_faulthandler_loop_watchdog.py::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack` (a child process) |
| The watchdog armed after the databases | `test_crawler_lifecycle.py`'s start tests over `FakeLoopWatchdog`, then the rc row |
| `/metrics` | `test_crawler_composition_wiring.py::test_full_mode_catalogues_queues_serves_the_webui_and_metrics_and_stops_on_restart`; `git grep -n crawler_up -- packages/crawler/src` empty |
| A catalog newer than the code, of random bytes | `tests/test_main.py::test_a_database_the_start_cannot_open_refuses_it_in_one_line_naming_the_file` (a child `python -m p2pwatch crawl` at `INFO`, three cases, its stderr the version line then the refusal) |
| A bug on one file of the reevaluation | `test_catalog_reevaluator.py::test_a_bug_on_a_file_skips_it_alone_its_trace_logged_for_the_first_bug_only` |
| A refused write on one file of the reevaluation | `test_catalog_reevaluator.py::test_a_refused_write_on_one_file_skips_it_in_one_line_and_the_pass_runs_again` |
| The scan raising midway | `test_catalog_reevaluator.py::test_a_scan_raising_after_two_files_ends_the_pass_the_file_left_skipped` |
| The policy unchanged | `test_catalog_reevaluator.py::test_each_start_runs_the_pass_the_second_with_the_same_policy_writing_nothing` |
| A pass completed | `test_catalog_reevaluator.py`'s notification tests; through the node, `test_crawler_composition_wiring.py::test_a_restart_on_the_same_policy_re_evaluates_the_catalogue_again` |
| A download amuled rejects | `test_download_starter.py::test_a_rejected_download_is_notified_once_over_two_rounds` |
| rc: the longest gap per channel, the first start on the v4 catalog, `healthy`, two lines on Discord, the Docker Engine | at the release candidate |

## What must not change

| Check | Result |
|---|---|
| The matching decisions on the real catalog | not run: the umbrella's comparison reads the operator's `catalog.db`. The lot touches no matching code: `git diff --stat origin/main...HEAD -- packages/crawler/src/p2pwatch/domain/matching` empty; the config adapter changes only by the fingerprint's removal (`crawler_config.py`, `yaml_loader.py`); the gate's golden corpus passes (2026-11-28) |
| `deploy/matcher.yml` | unchanged (`git diff --stat origin/main...HEAD -- deploy/` lists `compose.yml` alone); `python -m p2pwatch validate-config` on `deploy/`'s three files, `AMULE_API_PASSWORD` a placeholder: `Config valid`, exit 0 (2026-11-28) |
| The community notifications | `test_apprise_notifier.py` only gains the second line's test (+16, no line removed: `git diff --stat origin/main...HEAD`, 2026-11-28); its backtick tests pass over `code_span`, moved to the policy (180) |
| The supervisor's rebuilds and the crawler's restart | lot 4b6's tests pass, their construction changed (60) and their texts gaining a second line (10) |
| A healthy node | at the release candidate: no alert during an hour of searches |

## The lot's counts

- **0 fix-backs, 0 cascaded rebases, 1 run re-triggered**: block 170's, cancelled by the push of the handoff's draft on
  its branch. No pull request body the operator called unreadable. Fewer runs re-triggered than blocks: stacking cost
  no more than pull requests in series. Plus one correction block on top for the operator's review of #860 (190),
  which re-triggered none.
- **23 blocks against a ceiling of 23**, which the operator raised from the workflow's 19 to 22 (2026-11-28), then to
  23 for block 190 (2026-12-03).
- **Runs**: one per pull request, each at its branch's tip, #845 to #865 green and #866's started (`gh run list --event
  pull_request`, 2026-11-28); the tips of 85 (`90ca1bda`), 95 (`778e6414`) and 167 (`624a8f5b`) are the lead's spec
  corrections.
- **`main` did not move during the lot**: its tip is the lot's base, `840b4fbb` (2026-11-25), at 2026-11-28.
- **The operator's choices**: the spec's decisions (2026-11-25, 2026-11-26); the lot up to 22 blocks (2026-11-28); the
  fingerprint removed, blocks 165 and 167 (2026-11-28); CI deciding the compose smoke (2026-11-28); the backlog's new
  Debt entry (2026-11-28); the holistic MAJOR's fix, progress on an answer with no result alone (2026-11-28); for the
  review of #860, `armed()` renamed `exit_if_the_loop_freezes()` and `FaulthandlerLoopWatchdog`'s docstring led by
  what it does, in a block on top rather than a fix-back in 130 (2026-12-03).

## For lot 7 (the operator pages)

The spec's appendix D, and the pages this lot leaves inexact:

- `docs/operate.md:382` documents `/health`'s `{"status": "ok"}`.
- `docs/operate.md`'s "Ré-évaluation du catalogue au démarrage" says the pass runs only on a policy change, a
  fingerprint in `local.db`; its list of what the operations audience receives lacks the reevaluation's two
  notifications and the rejected download.
- `docs/troubleshooting-start.md:89, 97, 118, 132` quote `MigrationError: ...` lines, now one `Database refused,
  refusing to start: ...` line.
- `docs/troubleshooting.md:83` ("Le crawler n'a pas de healthcheck"), `docs/install.md:109` (only `ed2k` turning
  `healthy`) and `docs/migration-4x.md:113` (`p2pwatch Up`), since compose's healthcheck.
- `docs/install.md:46` asks only `Docker Compose version v2.x.x`, while compose's `start_interval` needs Docker
  Engine 25.0 or later (Docker's reference): the install page's prerequisites name the engine.
- A rejected download's filename between backticks in its notification and its log line.
- `docs/troubleshooting-start.md:162` quotes `amuled ed2k: off its network for 5 min`, still the start of its log line,
  now followed by `: impact: ...`.
- Every alert's two lines and its end, the stall alerts, a service's refusals alerting the other operations services,
  `connected to no network` gone from the log, the Node page's alerts, `docker ps`'s `unhealthy`, the watchdog's exit
  and its stacks in `docker compose logs p2pwatch`, "node online" reading as a fresh start.
- Already written by this lot: `p2pwatch_crawler_up` (as v4's `emule_crawler_up`) and `reevaluation_state` in
  `docs/migration-4x.md`.

## Pitfalls learned

- **Serena's index went stale on recent names from block 70 on**, silently: `find_referencing_symbols` missed
  references or gave offsets a few lines off (70, 80, 85, 90, 100, 160); it was current again in 110, 130, 140, 150,
  and in 190, whose `rename_symbol` from the port reached all 11 sites.
  From block 70 on, every teammate cross-checked each reference list with `git grep -n`, and 165, 167 and 170 used none
  of its tools. `safe_delete_symbol` leaves the comment line above a deleted constant (30).
- **`RelayedLogLine.message` is an alert's first line alone**, the plan's `message` the joined log line: a test reading
  `n.message` sees only the first line. `test_crawler_composition_wiring.py`'s `_SigtermAtRecord` matches a log line
  exactly, so a changed text fails there as a timeout (10).
- **A sender test through `send_what_is_left` cannot see a wrong skip**: the refusing sender would try the alert left
  for itself and remove it; one turn per send instead (20).
- **A reader port cannot land before its first `src` reader** (vulture), so the store and `/health` came in one commit
  (70); nor can a field (`about`, 40).
- **The stall watch's first look waits nothing**, so the 15 minutes count from the supervision's start (90).
- **`None` and 0 are both falsy**: the search worker tells a refused file from no decision changed with `is not None`
  (95).
- **`SKIP_COMPLETE` arises only for a target the config no longer lists** (`TargetStatus` is `lost` or `found`); a
  store whose reads keep failing fails the tracker and the starter both, only a read failing once tells them apart
  (100).
- **urllib's `HTTPError` is an `OSError`**, caught first so a 503 logs its status; urllib's timeout bounds each socket
  operation, not the request, compose's 3 s bounding the check (110).
- **A teammate that ends its turn waiting on a background task is not woken when it ends**: block 120 lost about 7
  hours (the backlog's new Debt entry).
- **A double implementing a port lives in `tests/fakes`**, even a spy one module uses, and one that breaks its port is
  exempted by name in `test_contract_subclasses.py` (130, 160). vulture counts no keyword of a call as a use: a
  callback Protocol mirroring `exit` takes a whitelist line (130).
- **The wiring tests now arm the real faulthandler in pytest's process**, 5 minutes: a wiring test that froze the loop
  would kill pytest then, its stacks in pytest's capture; arming reads `sys.stderr.fileno()`, which raises under
  `capsys` (130).
- **`caplog.at_level(logging.DEBUG)` on the root logger captures asyncio's `Using selector`**: capture on the module's
  logger (140).
- **A rejection's dispatch must follow `set_state`**, else a refused mark notifies again at each round (150).
- **A generator's raise finishes it**: a scan that raises can read no later file (160).
- **vulture matches names**: `LoadedConfig.policy_fingerprint` left unread was not flagged while a function of that
  name still existed (165).
- **The migrations already applied keep their mentions** of a removed concept (`local/0003`, `0009`, `0015`; 167).
- **v4.1.0 exposed the gauge as `emule_crawler_up`**, while the 4.x Prometheus fixtures carry the renamed series (170).
- **The lot breaks five dated instruments**, left as they are: "Not validated" lists them (110, 165, 167).
- **A new catalog logs its migrations at `INFO`**, 16 lines before a refusal of `local.db` on a first start; on a
  node whose catalog is current, the version line alone precedes it (180).
- **Serena's `rename_symbol` on a dataclass field reached its declaration alone**: the keyword arguments and the
  reads were renamed by hand over `git grep -w` (180).

## Not validated

- **Every rc row**: the longest gap between two searches per channel over 24 h, no watchdog exit during the first
  start upgrading the operator's v4 catalog, `docker compose ps` reading `healthy` once the node started, an alert on
  the operator's Discord in two lines, the operator's Docker Engine at 25.0 or later, no alert during an hour of a
  healthy node's searches.
- **Apprise's rendering of the second line** on a real Discord or ntfy: a single newline in Markdown, as the community
  bodies use. Measured by the holistic review on apprise 2.1.0's `convert_between`: to HTML, `nl2br` keeps the break
  (`<br />`), to TEXT the body passes unchanged (ntfy by default); Discord takes the Markdown as is, and its embed
  and ntfy's Markdown mode (`?format=markdown`) rest on their own renderers, which may join the lines (10).
- **`start_interval` on an engine before 25.0**: Docker's reference lists it from Engine 25.0; whether an older one
  refuses the service or ignores the key is not verified (120).
- **Five dated instruments the lot broke**, left untouched, under
  `agents/reference/2026-11-04-v5-audit-instruments/`; the umbrella reruns them at the release candidate:
  - `fault-isolation/test_fault_isolation.py:33, 265-277` imports `FakePolicyFingerprintStore` and calls
    `reevaluate_if_policy_changed(NodeId(...))`: it needs the fingerprint gone and `reevaluate()` (165).
  - `schema-migrations/main_check.py:27, 184` and `main_check_negative.py:27, 184` import and read
    `SqlitePolicyFingerprintStore`: their fingerprint check removed (165).
  - `migration-e2e/compare.py:153, 158` expects and reads `reevaluation_state`, which `local/0018` drops: it crashes
    where it printed a DIFF; the table removed from its expected list and its read (167).
  - `migration-e2e/crawl_with_trim.py:26` calls `build_command_line` without `webui_port`: it needs
    `webui_port=WEBUI_PORT` (110).
- **The watchdog's exit in the container**: the stacks in `docker compose logs p2pwatch`, the restart by
  `unless-stopped`, "node online" after it (130).
- **The compose smoke suite never green locally**: watched red locally on block 120's two tests, then the build failed
  on Docker Desktop's full disk. Green in CI for block 120 (`aa0a421b`): `14 passed, 1 skipped` on amd64 and arm64.
  No other Docker suite ran in this lot.
- Nothing ran against a real node: no real outage, stall, unrepaired object or rejected download, no refused service,
  no `local.db` migration `0018` on the operator's database, no reevaluation pass on the real catalog (the 7 s per
  pass is the fault-isolation spec's earlier measure), no real full disk or read-only catalog.
- The matching comparison on the real catalog (What must not change).

## `BACKLOG.md`

Reconciled by the closing block: the sub-entry "Lot 4c" of "v5 release readiness" deleted, the lot shipping with this
stack; under Debt, "No wait left unarmed in a session", agreed by the operator on 2026-11-28: an agent waiting on a
background task is woken by a mechanism, not by an instruction, block 120 having waited 7 hours with nothing running.
"The in-memory stores without a fake" stays, its fakes untouched by the lot. No holistic finding went to the backlog.

## Friction

- **Serena's index stale from block 70 on**: every teammate cross-checked its reference lists with `git grep`, and
  the closing block's one rename reached its declaration alone.
- **Inline code against the brief**: blocks 10 (one edit), 60, 80, 90 (empty heredocs), 100 (a no-op and a `cat >>`
  stub), 180 (one `python3 -c` edit).
- **Splits once built**: 80 into 80 and 85 (22 files), 90 into 90 and 95 (564 lines), 165 into 165 and 167 (535
  lines, 31 files); the operator allowed up to 22 blocks. The closing block, 26 files, passes the file bound too,
  kept whole by the operator.
- **A wait unarmed**: block 120 ended its turn on a background task and waited 7 hours (the backlog's Debt entry).
- **A page the lot made inexact without a test to say so**: `docs/operate.md`'s "Ré-évaluation du catalogue au
  démarrage" (blocks 165, 167), left to lot 7.

## Next step

The operator reads and merges the stack, rebased onto `main` if it moved. No release: v5 ships after lots 5 to 7 and
their release candidates.

Then lot 5, the webui: database reads off the event loop (which also frees `/health` from a page's read), abandon and
retry from the Node page (which answers the rejected download's notification), the heavy file page out of v5; D14 to
D16 of `agents/specs/2026-11-04-v5-release-readiness.md`, its own Discuss and Spec first.
