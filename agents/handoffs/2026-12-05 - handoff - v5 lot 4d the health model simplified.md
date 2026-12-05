# Handoff: v5 lot 4d, the health model simplified (tier Spec)

Drafted by block 180's teammate from the block reports (#870, #871, #873 to #888, the collapsed "Block report" of
each pull request body), its own and the lead's notes; corrected by the closing block (190) with the holistic review.
Spec: `agents/specs/2026-12-04-v5-lot-4d-health-model-simplified.md`, decisions D48 to D65, which replace lot 4b's D2,
D5 and D13, lot 4b6's D20 to D24, D26 to D29 and D32 to D34, and lot 4c's D42, D38's 15 minutes as a default, D47
extended by D56 (its appendix C), each marked `(Corrected ...)` in its own spec by block 10.

## Current state

- **No object is rebuilt and the crawler never restarts itself** (D48). The `Supervisor` takes the turns of one flat
  list of works, the webui's thread watch first, then the works over the aMule client, then each notification
  service's sender. It judges each work on its own turns, counted in the work's own task under `BUGS`, a
  `HealthRule(name="bugs", in_a_row=3)`: three turns in a row meeting a bug (a raise other than an `ExpectedError`, or
  a turn past its time limit) open `WorkBugsAlert` through `NodeHealth`, three without end it. Texts: `search 'keroro'
  amuled ed2k: a bug at each of its last 3 turns`, `cause: see this work's lines in the log`, the end `search
  'keroro' amuled ed2k: 3 turns in a row without a bug`. The opening and the end run inside the turn's boundary: a
  raise there is a bug of that turn alone, its work waiting the 60 s after a bug. `Restartable`, its builders,
  `_SupervisedObject`, `CrawlerFunction`, `CrawlerRestartError`, `CrawlerFunctionLost`, `WorksStillFailing` and the command line's exit 1 on a restart are
  gone; the composition opens the aMule client once and logs it out at the unwind, before the webui stops and the
  databases close.
- **The webui is served by the composition and relaunched by its watch** (D49). `ServedWebui`
  (`composition/served_webui.py`) holds the latest `UvicornServerThread`; `WebuiThreadWatch` (`webui thread watch` in
  the log) looks every minute, relaunches an ended thread (the latest stopped, a new thread, app and read
  connections), then raises a bug, so a thread ending at each relaunch opens the watch's alert at the third. Its time
  limit is the relaunch's join and start (5 s each) plus the margin, 310 s. The webui's lines lose `degraded`.
- **Every health rule fails after N checks in a row and recovers after N in a row, each part starting healthy** (D50).
  `HealthRule(name, in_a_row)`, `HealthState` without `UNKNOWN`, `Detections` gone. The counts: 3 for unreachable,
  searches failed, sends failed and bugs; 6 for a channel off its network; 1 for the password and the disk. "amuled
  reachable again" now comes at the third answered reading (3 min), not the ninth; a healthy start logs no health line.
- **No "not connectable" alert** (D51): a Low-ID channel shows on the dashboard's `Connectable` and in
  `p2pwatch_channel_connectable` alone.
- **An alert is its own key** (D52). `HealthAlert.about` is gone: `NodeHealth` keeps the open alerts by the frozen
  `HealthAlert` value, whose events carry only what names their subject and the run's constants. The download disk
  is `download disk amuled`, its events carry `client_name` (`amuled download disk low: ...`); `NotificationService`
  and `Audience` moved to `domain/observability/notification_service.py`, so the sends events carry the service typed
  (`notification_service`). A keyword listed twice refuses the start, naming `search.keywords` by index, in place of
  `dedupe_keywords`' silent dedupe, removed; a wiring test holds that the works the composition builds have distinct
  names.
- **Every alert's two events are named after their subject and condition, or after their rule alone, the end's with
  `Ended`** (D53, corrected): `ClientUnreachableAlert`, `ClientPasswordRefusedAlert`, `ChannelNotConnectedAlert`,
  `ChannelSearchesFailedAlert`, `DiskSpaceLowAlert`, `SendsFailedAlert`, `ProgressStalledAlert`, `WorkBugsAlert`. A
  service's alert reads `discord community does not take our notifications`, a timeout included.
- **`/health` answers 503 while any alert is open, one `DOWN` check per alert named by its first line, 200 otherwise**
  (D54). The smoke's waits pass before its channel alert opens; its wiring probe from `ed2k` reads `/metrics`; its disk
  floor is 1 MiB.
- **The notification outbox lives in memory only** (D55). `SqliteNotificationOutboxStore`, its ports, contract and
  fake, `SAVES_FAILED` and the `local.db` part are gone; `local/0019_drop_pending_notifications.sql` (`copy-before`)
  drops the table, which no release shipped. A notification left at an abrupt stop is lost. The four migration
  instruments of `agents/reference/2026-11-04-v5-audit-instruments/` are repaired against this `local.db`.
- **"node online" carries `alerts reset` as its second line** (D56).
- **Two settings in a new `health:` section** (D57): `client_status_interval_seconds` (60 s) and
  `no_progress_alert_after_seconds` (900 s), read by the status reading, the stall watch's look and delay, and the
  webui's freshness. An alert's duration reads in seconds unless whole minutes (`amuled unreachable for 4 s`).
- **Cross-key refusals** (D58): `download.poll_interval_seconds` at or above a third of the stall delay, the stall
  delay under twice the backoff's longest wait (780 s with the template's backoff); `cross_value_problems` reports
  every problem.
- **A Docker fault suite** (D59): `tests/faults/compose.yaml`, an overlay of the smoke stack with `gotify/server:3.1.1`
  pinned by digest, two operations services (one with a wrong token), short `health` settings and the downloads on a
  tmpfs with a 64 MiB floor. Three `compose_integration` tests in `test_compose_smoke.py`: amuled stopped then started
  (its alert then its end in gotify, `/health` listing it then not), a service refusing our sends (alerted on the
  other), the disk filled past its floor then freed. The fault isolation instrument is retired, its folder pointing to
  the suite (D65).
- **Step tests on events** (D60): the lifecycle and every step take an `EventDispatch` callback,
  `ObservabilityDispatcher.dispatch` in the composition; their tests read `FakeEventDispatch`
  (`tests/fakes/application/steps/`). The texts are held by the policy's tests, apprise's rendering, the webui's and
  one wiring test. `FakeStatusReadingStore` and `FakeNodeMetricStore` are gone, their tests on the in-memory stores.
- **The four client ports have contracts** (D61): `SearchClientContract`, `StatusClientContract`,
  `DownloadClientContract`, `SourceClientContract` (an outage raises the port's `ClientError`, never a transport
  error), run by `TestAmuleApiClient` over `FakeAmuleApiServer` and by the four fakes; `FakeTimedSearchClient` and
  `FakeNeverSuspendingSearchClient` exempted by name. `test_contract_subclasses.py` refuses two contracts of one
  subclass sharing a test or fixture name.
- **aMule's adapter declares `REQUESTS_PER_CALL = 4`** (D62), which `work_time_limits.py` reads; a call queued behind
  a failed login fails with it (`POST /auth/login: the login this call waited for failed`), a refused password keeping
  its `ApiAuthError`. Every time limit shortens.
- **The composition runs in named functions** (D63), each taking what the previous returned (`_Databases`,
  `_Observability`, `_serve_webui`, `_SupervisedWorks`, `_lifecycle`, `_run_then_close`).
- **The docs** (D64): architecture's health part opens on one table, every detection path a row (what, by what, after
  how many, when it ends, what follows); the glossary's head states what an entry holds, and lot 4's entries are
  definitions.

## Accepted limits

The spec's section 6, each reached by this lot:

- One outage can send several alerts: amuled unreachable sends its own, then a stall per channel and the downloads'.
- An outage at the rhythm of its rule opens and ends its alert at each cycle.
- A work's bugs are alerted, never repaired: the operator restarts the node or reports the bug.
- With the deploy template's single operations service, that service's refusals alert no one.
- A webui whose thread lives but no longer answers is caught by Docker's healthcheck alone.
- A webui thread ending at each relaunch, its port held elsewhere, is relaunched every minute, its alert open.
- A refused start notifies no one; the notifications left at an abrupt stop are lost.
- A crash or a watchdog exit reads as a normal start, "node online" then "alerts reset".
- An eD2k channel without a server keeps its alert open, so `/health` fails on the smoke and fault stacks after its
  window.
- A Low-ID node is never alerted, even one meant to be connectable whose forwarded port was lost.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #870 | `refactor/symmetric-health-rules` | N in a row both ways, no unknown state (the spec in its first commit) | 360, 22 (400, 17) |
| 20 | #871 | `refactor/not-connectable-alert-removed` | the "not connectable" alert removed | 190, 8 (180, 12) |
| 30 | #873 | `refactor/alerts-keyed-by-value` | each alert its own key, the disk naming its client | 354, 55 (670, 45) |
| 40 | #874 | `refactor/alert-event-names` | one form for the alert events, the sends text | 187, 17 (150, 14) |
| 50 | #875 | `feat/work-bugs-alert` | a work's bugs alert, a keyword listed twice refused | 417, 18 (250, 9) |
| 60 | #876 | `feat/health-on-open-alerts` | `/health` on every open alert | 74, 12 (230, 13) |
| 70 | #877 | `refactor/crawler-restart-removed` | the function lost and the crawler's restart removed | 586, 30 (560, 29) |
| 80 | #878 | `feat/webui-relaunched-by-its-watch` | the webui served by the composition, relaunched by its watch | 808, 20 (200, 8) |
| 90 | #879 | `refactor/object-rebuilds-removed` | the rebuilds removed | 2 552, 42 (1 900, 50) |
| 100 | #880 | `refactor/outbox-in-memory` | the outbox in memory, its table dropped | 1 231, 31 (1 050, 38) |
| 110 | #881 | `feat/node-online-alerts-reset` | "node online"'s second line | 20, 7 (80, 8) |
| 120 | #882 | `feat/health-settings` | the two settings, the poll interval refused | 620, 28 (450, 22) |
| 130 | #883 | `test/step-tests-on-events` | the steps' events through a callback, their tests on events | 1 555, 49 (700, 35) |
| 140 | #884 | `test/client-port-contracts` | the four client ports' contracts | 661, 14 (430, 13) |
| 150 | #885 | `refactor/amule-requests-per-call` | the adapter's requests per call, the real-time margins | 158, 7 (120, 6) |
| 160 | #886 | `refactor/crawler-composition-steps` | the composition in named steps | 560, 1 (300, 2) |
| 170 | #887 | `test/docker-fault-suite` | the Docker fault suite | 289, 4 (520, 7) |
| 180 | #888 | `docs/health-architecture-and-glossary` | architecture's health table, the glossary's definitions | 186, 3 (420, 5) |
| 190 | | `docs/lot-4d-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | 169, 24 (100, 4) |

- **19 blocks, the workflow's ceiling.** Each measured by the workflow's commands against its parent branch at its
  pushed tip, after the cascade (2026-12-05); the estimates are the spec's section 5. Blocks 40 and 50 grew with their
  fix-backs (186 to 187 lines; 362 lines and 12 files to 417 and 18). The lot as a whole, at the closing block's tip:
  171 files, +5 041 / -6 619 outside the dated directories (`git diff --shortstat origin/main...HEAD`, 2026-12-05).
- **Past a bound**: blocks 10, 30 and 190 (files); 70, 80, 90, 100, 120 and 130 (both); 140 and 160 (lines).
  Section 5 records that the operator cut the lot by subject rather than by the bounds (2026-12-04); the operator
  accepted block 10 at 22 files (2026-12-05) and said the lead need not ask again, so no later block asked.
- **Departures, per block** (each as its report states it; the lasting ones written `(Corrected: ...)` in the spec):
  - **10**: appendix C gains 4b6's D26 and D27; tests whose proof rested on an `unknown to healthy` line now fail
    first, then heal (the sends that worked, the outbox's save, the status reading's channel).
  - **20**: `ChannelField` and the `field` discriminator go with the `connectable` arm, leaving `connected` alone.
  - **30**: the move creates `domain/observability/notification_service.py`, `NotificationService`'s naming test
    moving to `test_notification_service.py`; the disk's part carries its `client_name`.
  - **40**: the glossary's `health alert` gains the events' naming form; `NotificationsNotSaved`,
    `WorksStillFailing` and `CrawlerFunctionLost` left for the blocks removing them. Fix-back `1a44188b`:
    `ServiceSendsFailedAlert` renamed `SendsFailedAlert`, the operator's decision below.
  - **50**: the work's bug count read from the rebuilds' per-name record (`_SupervisedObject.turns_of`) until block 90
    (a task's own count restarted healthy at each rebuild); both events carry `in_a_row`, the policy unable to read
    `BUGS`; the keyword refusal names repeats by index; the alert's tests put each work over an object of its own.
    Fix-back `1f14c5e0`: `dedupe_keywords` removed, its module, tests and two call sites, the operator's decision
    below.
  - **60**: the smoke's disk floor lowered from 10 GiB to 1 MiB, so a runner under 10 GiB free passes its first
    `healthy` wait; architecture §10.1, §13 and `testing.md` §3.4 corrected.
  - **70**: `shutdown_bound` keeps its `close` and loses its `if not timeout.expired()` guard; the supervisor still
    awaits the shutdown through `asyncio.wait`; tests rewritten where their proof outlives the restart
    (`unrepaired_at()`, the notifier's 30 entries per service).
  - **80**: the watch's time limit covers the relaunch's join too (310 s); `composition/served_webui.py` replaces
    `webui_restartable.py`, the glossary gaining `served webui`; `Supervisor(works=...)` required, `works=()` at twelve
    sites until block 90.
  - **90**: `notification_sending` moves to `composition/notification_sending.py`; the lifecycle keeps its own notifier
    for the last sends; appendix B's 60 s test loses one comment line made false; `UNREPAIRED` becomes `WORK_BUGS`.
  - **100**: "a restart with notifications not yet sent" held by a wiring test starting on a `local.db` at version 18
    holding a pending row; `NotificationOutbox` loses its logger; architecture keeps its `local/0017` sentence.
  - **110**: the glossary's `notification` widened to "node online"'s `detail`, as `RelayedLogLine`'s docstring.
  - **120**: an alert's duration in seconds whenever it is not whole minutes (`90 s`); the channel's "off its network
    for ..." follows the interval too; `deploy/crawler.yml` gains no `health:` section; `docs/migration-4x.md` left to
    lot 7.
  - **130**: `FakeEventDispatch` in `tests/fakes/application/steps/`, `test_fake_files.py` gaining that ring; two more
    modules converted than appendix C counted (`test_status_watcher.py`, `test_supervisor.py`); the spy keeps whether
    the loop ran a callback before each event; three sender tests renamed, their routing tested in the dispatcher.
    After the cascade, `ff5c33fe`: its branch rebased cleanly but still named `ServiceSendsFailedAlert` (8
    references), fixed by its teammate.
  - **140**: a sixth structure check (no two contracts of one subclass share a test or fixture name);
    `FakeNeverSuspendingSearchClient` exempted; `StatusClientContract` states `ClientAuthError`; `FakeSearchClient`
    skips the budget test.
  - **150**: the login fix (the class 2 answer below); a login cut in flight fails the calls behind it too; the queued
    calls raise `ApiUnreachableError`, a refused password aside; the wiring test computes its limits from the constant.
  - **160**: six named functions, not four (`_serve_webui`, `_run_then_close`); the status reading store joins
    `_Observability`; two comments kept (the exit order of `PosixProcess` and `resource_stack`, the watchdog armed by
    the run alone).
  - **170**: the tests live in `test_compose_smoke.py`, sharing its private harness; the compose file an overlay in
    `tests/faults/`; gotify 3.1.1 rather than 3.2.0, published the day before; `GOTIFY_TOKEN` passed through, not
    interpolated with `:?`; `/health` read with curl from gotify's container.
  - **180**: architecture's health part is four sections around the table (10.1 the table, the rules and the alerts;
    10.2 the external dependencies; 10.3 a work's bugs and the webui; 10.4 the stalls); the glossary's older
    `reevaluation`, which lot 4c rewrote, counted among lot 4's entries.
  - **190**: D53 marked `(Corrected: ...)` too, beside the names table and block 40, its form being the one the
    operator's name changed; `ObservabilityPlan.skipped_service`, typed `NotificationService` since block 30, kept:
    a compound, which the glossary's rule allows (the lead, 2026-12-05); the login test stops at the unreachable alert
    rather than at `crawler started`, a turn cut while it connects leaving a socket that a later test's garbage
    collection reports; the Node page's test reads the new second line autoescaped (`work&#39;s`), as its other
    assertions read the raw HTML.
- **Class 1**: block 30, architecture's location table and §10's `skipped_service_name`, the glossary's `health alert`,
  `open alert` and `external dependency`; 40, a test local renamed `taking_again`; 80, `crawler_composition.py`'s
  module docstring and `HealthChecker.check_health`'s; 90, architecture §3 (`webui thread watch`) and §10.2 (the
  recovery at 3 in a row), the docstrings still resting on a rebuild, the deleted fake's own-tests entry in
  `pyproject.toml`; 120, `docs/operate.md`'s "Ces durées sont fixes" and architecture's stall paragraph; 180,
  architecture §3 (the status wait reading the setting), §4 (the supervisor running the works the composition
  built, not objects), §5 (the alert's durations and its end), §12's health row, and the glossary's `interval`
  dropping its 7 days, a threshold under the head's rule. None elsewhere, 190 included.
- **Class 2 questions**: block 150, the declared worst call (6 requests) was false: each call queued behind a failed
  login tried its own, the n-th waiting n bounds. Fix proposed: the queued calls fail with the login ahead, the worst
  call 4 requests. The operator: "Ok" (2026-12-05); spec corrected by `7307f958`. None in the other blocks.
- **The operator's two decisions after block 180** (2026-12-05), each a fix-back in its block, marked
  `(Corrected: ...)` in the spec by the closing block:
  - Block 40's `ServiceSendsFailedAlert`, whose bare `Service` broke the glossary's `notification service` row:
    renamed `SendsFailedAlert` (and `SendsFailedAlertEnded`), the operator asking for a shorter name than the lead's
    first proposal, `NotificationServiceSendsFailedAlert`: the rule's own name, as `DiskSpaceLowAlert` is its rule's.
    The closing block renamed its field `notification_service` and stated the form in the glossary and architecture
    §10.1.
  - Block 50's keyword refusal: section 4's "today: the keyword searched twice" was false, `dedupe_keywords` already
    searched it once. Option A: the refusal kept, `dedupe_keywords` removed (its module, tests and two call sites). It
    breaks a 4.x `crawler.yml` listing a keyword twice: lot 7's migration guide.
- **What the spec got wrong**, beyond the corrections above, each marked `(Corrected: ...)` by the closing block where
  the claim stood: section 4's keyword "today" (50); block 60's smoke reasoning, the first channel alert more likely
  `ChannelSearchesFailedAlert` about 2 min in than one after 6 readings (reasoned, not measured); block 80's time
  limit, 310 s rather than the start's 5 s; block 120's durations, any off a whole minute in seconds; block 140's sixth
  check and second exemption; appendix D's migration guide, without the keyword and the backoff refusals. Left
  unmarked, facts measured before the lot: appendix C's 17 modules on `ObservabilityOverFakes` (two more, 130) and its
  `cross_value_problems` "one problem at most" (now every one, 120). Also: the floor makes two per-key bounds
  unreachable (a backoff cap above 43 200 s without jitter, a poll interval at or above 28 800 s, 120); appendix A's
  block 180 listed the glossary's exclusions by word count alone, so `interval`'s 7 days escaped it (180).
- **Blockers**: none.

## The holistic review's findings, and their exits

`lot4d-holistic` over `git diff origin/main...origin/docs/health-architecture-and-glossary` (base `95001672`, top
`a32ecdaa`, `.reviews/v5-lot4d-holistic.md`, gitignored): CRITICAL 0, MAJOR 2, MINOR 9. Every finding fixed in the
lot, by the closing block, one MINOR's new text chosen by the operator.

| Finding | Exit |
|---|---|
| MAJOR: the end of a work's alert held by no test inside the turn's boundary, two mutants surviving the suite (the end out of the `try`, stopping the node; a raising end not waiting the 60 s of a bug) | fixed: `test_supervisor.py::test_an_end_of_a_work_s_alert_that_raises_fails_that_turn_alone_its_next_60_s_later`, red against each mutant |
| MAJOR: a 4.x backoff whose longest wait passes half the stall delay now refused, missing from lot 7's list | fixed: appendix D's migration-guide line, marked; this handoff's "For lot 7" |
| The webui's freshness reading the setting held by no test | fixed: `test_crawler_composition_wiring.py::test_the_dashboard_reads_a_reading_older_than_two_status_intervals_out_of_date`, red against a minute |
| The client's `open()` at start held by no test since block 90 | fixed: `test_crawler_composition_wiring.py::test_a_node_starting_while_amuled_is_down_tries_its_login_before_it_starts`, red against `pass`; the call kept, appendix A's block 90 asking for it |
| `WorkBugsAlert`'s second line false for a turn cut at its time limit (no trace) and for the webui watch's port held elsewhere | fixed: `cause: see this work's lines in the log`, true of every path (the operator, 2026-12-05); `test_policy.py` and the Node page's test watched red on the old text; appendix D and block 50 marked |
| Spec claims contradicted by the code, unmarked | fixed: `(Corrected: ...)` beside each (durations off a whole minute, 310 s, the smoke's first alert, the contracts' sixth check) and beside the two operator decisions |
| `SendsFailedAlert`'s bare field `service`; the glossary and §10.1 stating `<subject><condition>Alert` alone | fixed: `notification_service`; the form as built stated in the glossary's `health alert` and architecture §10.1; `ObservabilityPlan.skipped_service` kept, a compound the glossary's rule allows |
| Two names for one concept: `degraded_for_seconds`, `stall_after` | fixed: `not_connected_for_seconds`; `no_progress_alert_after` in `StallWatch` and the cross-key rules |
| This handoff's stale lines (rows 40 and 50, the current state's event name, the lot's total) | fixed: measured again at each pushed tip |
| `architecture.md:998`, "sa règle entre valeurs" | fixed: "ses règles entre valeurs" |
| The fault isolation README claiming the suite plays the backoff overflow probe | fixed: `test_backoff.py::test_a_delay_past_a_floats_range_is_the_cap` named as its holder |

## The tests watched failing

Each block's report lists every red step with its failure line, in its pull request body; one line per block here.

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | 50 tests over a stub keeping the old window and `UNKNOWN`: the rule's recovery (`HEALTHY is FAILING`), the alternating pattern, the unreachable end at the third answer, the 3 min cycles, the healthy start (`unknown to healthy` lines), the channel's sixth reading, the bugs' third clean turn | one test failed on its own timing (a search ending at 510 s past a 500 s run), the run lengthened |
| 20 | the Low-ID node for 10 minutes (`'amuled ed2k: not connectable for 5 min'` sent) | the removals proven by the gate |
| 30 | the two disks over a stub (`Right contains one more item: DiskSpaceLow(client_name='amuled 2', ...)`), the disk's name, its texts | the key's invariant by a mutation (`eq=False`); the supervisor's kept alert by a mutation; the move by the gate |
| 40 | the policy's sends text, three sender tests (`refuses` against `does not take`) | the renames by the gate |
| 50 | the policy's two events, the alert at the third bug (`[] == [(HealthAlert..., 130.0)]`), its end, a raising opening (`ExceptionGroup`, the supervision stopping), the keyword refusal (`DID NOT RAISE`) | the raising test moved to a raising dispatcher callback and was not watched red again, until the holistic review (`RuntimeError: an alert the outbox cannot hold` escaping in the group); the distinct-names wiring test a guard, green from its first run |
| 60 | `/health` under an outage and a stall (`200 != 503`), the alerts named by their first lines, `DescribeHealth` over a stub | the 200 side green throughout |
| 70 | the bugs test now running on past 904 s, the watchdog disarmed by another raise, the bound's deadline on the close | the restart's removal proven by the gate |
| 80 | the supervisor's list, the watch's relaunch and log name, `ServedWebui` (relaunch, stop, a port held elsewhere, a start cut while binding), the server thread's text, the wiring's time limit (`300 s` against `310 s`) | stubs that let a context manager be collected passed until held alive |
| 90 | the other works going on (`Right contains 5 more items`), one alert open for an hour (`WorksStillFailing` left), the end at 190 s, the logout pushed on the stack | the removals proven by the gate |
| 100 | `0019` (`user_version 18 == 19`), the opener's tables, the restart's notification lost, the outbox's loop over a one-round stub | the removals proven by the gate |
| 110 | the policy's two `CrawlerStarted` cases, the two wiring tests | |
| 120 | the cross-key problems, the `health` schema, the durations in seconds, `is_reading_fresh`, the status watcher at 2 s, the stall watch at 2 min, the composition's intervals; the wiring test at 50 ms written after the code, watched against the parent's `src` | |
| 130 | 86 failures over a `FakeEventDispatch` keeping nothing, every one an `AssertionError` | the dispatcher's two moved guards and section 4's "an alert reworded" proven on scratch edits, reverted |
| 140 | the four contracts over a scratch stub, the duplicate-name guard, the binding, an adapter subclass re-raising httpx's cause (`httpx.ConnectError`) | |
| 150 | the queued first calls (`8 == 1`), the queued renewal (`9 == 2`), the cut login (the message), the worst call (`4 == 6`) | the refused password a guard, green before and after; the margins changed no behaviour |
| 160 | none: no behaviour changed | the 20 wiring tests unchanged; the stack's pushes and the log lines up to `crawler started` identical, by a throwaway plugin outside the repository |
| 170 | the three Docker tests on a stack without a service, then without the wrong-token service, then without the tmpfs and floor | local native engine: `17 passed, 1 skipped` |
| 180 | none: no behaviour changed | the gate and `poe docs-build --strict` hold it |
| 190 | the raising end, against the end out of the `try` (`ExceptionGroup: unhandled errors in a TaskGroup`, `RuntimeError: an end the outbox cannot hold`) and against the raise not counted (`At index 6 diff: 220.0 != 270.0`); the dashboard, against a minute (`AssertionError: Read at 2026-12-05 12:33Z.`); the start's login, against `pass` (`assert [] == ['amuled unre... loops retry']`); the work's bugs' second line, against the old text (`test_policy.py`: `... cause: a bug in p2pwatch, its trace in the log" != "... cause: see this work's lines in the log"`; the Node page: `At index 4 diff`) | the first three tests of code already there, each watched red by a mutation of `src`, reverted; the renames proven by the gate |

## Section 4's rows, where each is held

| Row | Test |
|---|---|
| One search meets a bug three turns in a row | `test_supervisor.py::test_a_work_meeting_a_bug_at_three_turns_in_a_row_opens_its_alert_the_others_going_on`, `::test_the_alert_of_a_work_s_bugs_ends_at_its_third_turn_in_a_row_without_a_bug` |
| That search meets bugs for an hour | `test_supervisor.py::test_a_work_meeting_a_bug_at_every_turn_for_an_hour_keeps_its_one_alert_open_all_along` |
| Opening that alert raises | `test_supervisor.py::test_an_opening_of_a_work_s_alert_that_raises_fails_that_turn_alone`; its end, `::test_an_end_of_a_work_s_alert_that_raises_fails_that_turn_alone_its_next_60_s_later` (190) |
| The webui's thread dies | `test_webui_thread_watch.py::test_a_thread_ended_is_relaunched_at_the_watch_s_next_look_one_bug_and_no_alert`, `test_served_webui.py::test_a_webui_whose_thread_ended_serves_again_once_relaunched` |
| amuled stops answering, then answers | `test_status_watcher.py::test_unreachable_alerts_at_two_minutes_and_ends_at_the_third_answer`; on the stack, `test_compose_smoke.py::test_amuled_stopped_then_started_is_alerted_then_ended` |
| A link down 3 min, up 3 min, over and over | `test_status_watcher.py::test_amuled_down_3_min_then_answering_3_min_over_and_over_alerts_and_ends_each_time` |
| A start with every part healthy | `test_status_watcher.py::test_a_start_with_every_part_healthy_logs_no_change_of_health` |
| A node in Low-ID for 10 minutes | `test_status_watcher.py::test_a_node_in_low_id_for_ten_minutes_alerts_nothing` |
| Two clients' download disks both low | `test_node_health.py::test_the_download_disks_of_two_clients_both_low_keep_an_alert_each` |
| `/health` while amuled is down | `test_app.py::test_health_is_503_under_an_outage_or_a_stall_alert_alone[an-outage]`, `test_describe_health.py::test_an_outage_and_a_work_s_bugs_are_both_described`; on the stack, the amuled Docker test |
| `/health` with no alert open | `test_app.py::test_health_is_200_with_no_alert_open` |
| A restart with notifications not yet sent | `test_crawler_composition_wiring.py::test_a_notification_a_stop_left_unsent_is_lost_once_the_node_starts_again` |
| `local.db` after the first start | `test_sqlite_database_opener.py::test_open_local_creates_the_tables_and_versions_the_schema`, `test_local_migration_0019.py::test_0019_drops_the_pending_notifications_and_their_rows` |
| Any start: "node online", then "alerts reset" | `test_policy.py::test_plan_observability_maps_every_event`; `test_crawler_composition_wiring.py::test_full_mode_catalogues_queues_serves_the_webui_and_metrics_and_stops_on_restart`, `::test_observer_mode_crawls_its_config_files_with_one_ed2k_search_until_a_sigterm` |
| A notification service that never answers | `test_policy.py::test_plan_observability_maps_every_event` (the text), `test_notification_sender.py::test_a_send_past_its_timeout_is_a_failed_send_logged_in_one_line_and_removed` (a timeout fails the rule) |
| `health.client_status_interval_seconds: 2` | `test_status_watcher.py::test_a_status_interval_of_2_s_reads_every_2_s_and_alerts_unreachable_for_4_s`, `test_amule_client_works.py::test_amuled_read_every_2_s_alerts_unreachable_at_4_s_its_channels_stalling_at_2_min` |
| `no_progress_alert_after_seconds: 120`, the template's backoff | `test_crawler_config_schema.py::test_a_stall_delay_the_shipped_backoff_can_wait_through_is_refused_naming_its_key` |
| The same with `cap_seconds: 30` | `test_crawler_config_schema.py::test_the_health_values_build_its_config`, `test_stall_watch.py::test_a_stall_delay_of_2_min_alerts_kad_at_2_min_looked_at_every_2_s` |
| `download.poll_interval_seconds: 300` | `test_crawler_config_schema.py::test_a_poll_interval_of_300_s_is_refused_naming_its_key`, `test_crawler_config.py::test_a_poll_interval_at_a_third_of_the_stall_delay_is_a_problem` |
| A keyword listed twice | `test_crawler_config_schema.py::test_a_keyword_listed_twice_is_refused_naming_each_repeat_without_its_text`; `test_crawler_composition_wiring.py::test_every_work_the_node_builds_has_a_name_of_its_own` |
| Two cross-key problems | `test_crawler_config.py::test_every_problem_across_values_is_reported` |
| The Docker suite: amuled stopped, then started | `test_compose_smoke.py::test_amuled_stopped_then_started_is_alerted_then_ended` (`compose_integration`) |
| The Docker suite: a wrong token | `test_compose_smoke.py::test_a_service_refusing_our_sends_is_alerted_on_the_other` |
| The Docker suite: the disk past its floor | `test_compose_smoke.py::test_the_disk_filled_past_its_floor_then_freed_is_alerted_then_ended` |
| An alert reworded | proven by block 130 on a scratch edit, reverted: `test_policy.py` 5 failed, the step tests 416 passed |
| A client adapter letting an HTTP error through | the four `*_client_contract.py` under `tests/contracts/application/ports/driven/`, run by `test_amule_api_client_contracts.py::TestAmuleApiClient` (23 tests, outages over a stopped server included) |
| The aMule adapter's worst call | `test_amule_api_client.py::test_a_call_at_its_worst_takes_the_requests_the_client_declares` |
| The four migration instruments | run by block 100: `main_check.py` `ALL FIELD CHECKS PASSED`; `main_check_negative.py` its 14 planted shifts; `compare.py` on `v4_create.py`'s bases the two rows it plants; `crawl_with_trim.py`'s patch through `merge --output` (exit 0), its crawl not run |
| rc: a healthy node sends no alert during an hour of searches | at the release candidate |

## What must not change

| Check | Result |
|---|---|
| The matching decisions on the real catalog | not run: the umbrella's comparison reads the operator's `catalog.db`. The lot touches no matching code: `git diff --stat origin/main...HEAD -- packages/crawler/src/p2pwatch/domain/matching` empty (2026-12-05) |
| `deploy/matcher.yml` | unchanged: `git diff --stat origin/main...HEAD -- deploy/` lists `compose.yml` alone, its comment (2026-12-05); `python -m p2pwatch validate-config` on `deploy/`'s three files, `AMULE_API_PASSWORD` a placeholder: `Config valid`, exit 0 (block 120, 2026-12-05) |
| The community notifications | `test_apprise_notifier.py` changes only its imports, block 30's move (`git diff origin/main...HEAD`, 2026-12-05); `test_policy.py`'s community cases untouched |
| A bug failing its turn alone, its work waiting 60 s | `test_supervisor.py::test_a_bug_fails_its_turn_alone_logged_with_its_trace` unchanged in body; `::test_two_turns_of_a_work_meeting_a_bug_at_once_are_never_closer_than_60_s` loses one comment line made false by block 90 (`Its third bug in a row rebuilds its object ...`), its code unchanged. Their shared helpers changed (`_supervised` lost `function=None`, the dispatch a callback) |
| A turn cut at its time limit | `test_supervisor.py::test_a_turn_still_running_at_its_time_limit_is_cut_as_a_bug_and_its_work_goes_on`, unchanged in body |
| The loop watchdog's exit | `test_faulthandler_loop_watchdog.py::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack`, unchanged in body; its builder now takes the timeout (150) |
| A healthy node | at the release candidate: no alert during an hour of searches |

## The lot's counts

- **2 fix-backs** (40, `1a44188b`; 50, `1f14c5e0`, the operator's two decisions) **plus block 130's consequent fix**
  (`ff5c33fe`), **1 cascade, 15 runs re-triggered**, all green, fewer than the 19 blocks: stacking cost no more than
  pull requests in series. The cascade was by hand: `gh stack rebase --no-trunk` stopped on block 70's conflict and its
  abort restored every branch, so the lead rebased branch by branch (`git rebase --onto`), each conflicting branch's
  teammate resolving it (70, 2 files; 90, 1; 100, 6; 160, 1) and running the gate green. Beside the 15, 9 duplicate
  runs cancelled (`gh run list --commit` at each tip, 2026-12-05). No pull request body the operator called
  unreadable. Then the closing block's own run.
- **19 blocks**, the workflow's ceiling, the closing one included.
- **Runs**, at their tips: #870 `47457585070`, #871 `47458542472`, #873 `47461458958`, unmoved by the cascade; after
  it, #874 `47516315454`, #875 `47516286822`, #876 `47516284180`, #877 `47516312088`, #878 `47516340635`, #879
  `47516305194`, #880 `47516346458`, #881 `47516339491`, #882 `47516304046`, #883 `47516301843`, #884 `47516319948`,
  #885 `47516356106`, #886 `47516350017`, #887 `47516315017`, #888 `47516345697`, all green (`gh run list --commit`,
  2026-12-05). The closing block's: its pull request's report.
- **The lead's spec corrections**, each the first commit of the block above the one that found it: `a7c18340`
  (appendix C's D26, D27; found by 10), `575e7eb7` (the Low-ID alert's other mentions; 20), `31b47af3` (the bug count
  until block 90; 50), `48892351` (how each instrument passes; 100), `b6707a83` (the poll interval's refusal for the
  migration guide; 120), `7307f958` (the queued calls; 150's class 2); on `42a5dabb`, a stray duplicate row of section
  4 removed.
- **`main` did not move during the lot**: its tip is the lot's base, `95001672` (`git fetch`, 2026-12-05).
- **The operator's choices**: the spec (2026-12-04); block 10 at 22 files, and no more asking for a block past a bound
  (2026-12-05); block 150's fix (2026-12-05); the lead dropping three stale `gh stack` trackings of lot 4b (2026-12-05);
  `SendsFailedAlert` and option A for the keyword refusal (2026-12-05); `WorkBugsAlert`'s second line `cause: see this work's lines in the log` (2026-12-05).

## For lot 7 (the operator pages)

The spec's appendix D, and the lines this lot leaves inexact, at block 180's tip:

- `docs/operate.md:269` (the "non joignable" alert) and `:383` (`/health`'s `{"status": "ok"}`), `docs/high-id.md:49`,
  `docs/migration-4x.md:146`, `docs/troubleshooting.md:113` (Low-ID's alert), `:83` ("Le crawler n'a pas de
  healthcheck"), `docs/install.md` (`/health` failing under any alert).
- `docs/migration-4x.md:248` (`webui degraded`, 80) and `:161` (the start notification's first line alone, 110); a
  4.x `crawler.yml` listing a keyword twice (50) or a poll interval of 300 s or more (120) now refused, and one whose
  backoff's longest wait passes half the stall delay (120): a `search.backoff.cap_seconds` above 346 s at the shipped
  jitter of 0.3, above 450 s without, refused under `health.no_progress_alert_after_seconds`, a key no 4.x file holds.
  The remedy: lower `search.backoff.cap_seconds` or raise `health.no_progress_alert_after_seconds`.
- A work's bugs alert and its remedy; no crawler restart; the webui relaunched in the process; "alerts reset"; a
  second operations service or an outside watch of `/health`; several alerts per outage; the two `health` settings
  (`settings.md`, written by 120).

## For lot 5

- The webui's thread is relaunched in the process (D49): the off-loop reads must close their worker threads'
  connections with each thread they relaunch.

## Pitfalls learned

- **Serena's index was stale from block 20 to block 110**: `find_referencing_symbols` returned 1 of 6 references (20);
  `rename_symbol` reached 1 of 6 sites (30); renames written at shifted offsets (`ChannelNotConnectedAlertgraded(`,
  40), whose garbled imports `poe fix`'s `ruff --fix` then deleted as unused; `IndexError` before answering (70, 80);
  `find_implementations` returned nothing for four ports with seven implementations (140); nothing for a module
  constant (160). From block 50 on, `ruff check` before `poe fix`, and `git grep -n -w` against every reference list.
  Still so in the closing block: `rename_symbol` on `SendsFailedAlert.service` changed its declaration alone, on its
  end's the declaration and one `case` arm's two reads, on `degraded_for_seconds` the declaration and one read; every
  keyword argument and the other reads by `replace_in_files` with an expected count (2, 14, 8). A parameter is no
  symbol: `stall_after` by `replace_in_files` alone (17).
- **A turn cut while it connects leaves its socket open**, which a later test's garbage collection reports as an
  unraisable `ResourceWarning`, failing that test instead (anyio's `connect_tcp` in the allocation stack): a wiring
  test stops the node once the works' first turns have ended (190).
- **amuled down still publishes a reading** (its status `None`): a wiring test that wants a reading to age changes
  amuled's password after the first, every later reading refused and none published (190).
- **A stub entering a context manager without holding it lets it be collected**, its `finally` running at once: the
  stub passes for the wrong reason (70, 80). Hold the context alive to watch it fail.
- **A raising double of a port cannot live in a test module** (`test_no_class_under_tests_outside_its_fakes_implements_a_port`):
  a callback `Protocol` the step already takes needs no fake (50).
- **A spy shared by a step and the node's health mixes their events**: give the node's health its own (130).
- **A class inheriting several contracts runs one of two same-named tests without a word**; the structure test now
  refuses it (140). A fixture override that skips leaves the test's later fixtures unrun, their lines uncovered:
  pytest sets fixtures up in argument order (140).
- **A count of logins ended is kept in a `finally` around the request alone**, so the lock's next holder sees it; the
  cut-login test, should it regress, fails only after the full 60 s bound (150).
- **A re-indented body counts each moved line**: block 160 measured 609 lines with the functions above the class, 560
  in call order (160).
- **The floor compares `timedelta`s**, whose microsecond rounding absorbs the float noise of `cap x (1 + jitter)`
  (120).
- **The disk alert prints its floor in GiB to one decimal**: 64 MiB reads `0.1 GiB`, under 0.05 GiB `0.0 GiB` (170).
- **On the fault stack, Kad's stall opens, ends and opens again within a minute**; gotify's `limit=200` holds the
  first minute's messages (170). Compose interpolates the whole file at each call, so a token created after the first
  `up` is passed through, not `${...:?}` (170).
- **`python -I` ignores `PYTHONPATH`**: `v4_create.py` on v4.1.0's code runs without it (100).
- **`FakeNotifier(refusing=...)` reads its collection at each send** (10).
- **A lead's command switching branches moves a teammate's uncommitted changes**: the lead's `git switch main` during
  block 10, nothing lost (the lead's notes). A lead's command never switches branches while a teammate works.

## Not validated

- **Every rc row**: no alert during an hour of a healthy node's searches, and lot 4c's rows still open.
- **The Docker suites under Docker Desktop**: block 170 ran the compose suite on the native engine, the aMule image
  retagged from `ghcr.io/mission-titar/p2pwatch-amule:main`; arm64 in CI alone. Blocks 60 to 160 ran no Docker suite
  locally; CI decides.
- **When the smoke's first channel alert opens**: reasoned (60), not measured; CI shows no crawler log.
- **`api_integration` against a real amuled**: the contracts (140) and the login fix (150), and the shorter time
  limits on a running node.
- **`compare.py` on the operator's data and `crawl_with_trim.py`'s crawl** (100), which need a copy of the node and a
  compose stack; migration `0019` on the operator's `local.db`, a v4 one that never had the table.
- **A real Discord's rendering of "alerts reset" and of a work's bugs alert** (50, 110); gotify's, through apprise,
  read by the fault suite.
- **The matching comparison on the real catalog** (What must not change).

## `BACKLOG.md`

Reconciled by the closing block: the sub-entry "Lot 4d" of "v5 release readiness" deleted; "The in-memory stores
without a fake" deleted (block 130 implemented it); the refusal of two clients of one name added to stage 5's entry
(the operator, 2026-12-04). No holistic finding sent there.

## Friction

- **Serena's stale index**, blocks 20 to 110, and its empty answers in 140 and 160: every teammate cross-checked with
  `git grep -w`.
- **Blocks past the bounds**: ten blocks, by the operator's cut by subject; the estimates ran low on 80 (four times)
  and 130 (twice), high on 30, 60, 170 and 180.
- **Block 180 piped `poe check` through `tail`**, against the brief; it ended `GATE GREEN`.
- **A naming question answered nine hours later**: asked at block 40 (about 01:35 UTC), answered after block 180
  (about 10:45 UTC); the lead kept stacking meanwhile, so the fix-back cost a cascade over the 14 blocks above it and
  four conflict resolutions, then block 130's fix. The keyword question waited behind it, one question per message.
- **`gh stack rebase` gave up on the first conflict**: its abort restored every branch, and the cascade went on by
  hand, branch by branch.
- **A lead's command switching branches** in the shared tree while block 10's teammate worked (Pitfalls).

## Next step

The operator reads and merges the stack, rebased onto `main` if it moved. No release: v5 ships after lots 5 to 7 and
their release candidates.

Then lot 5, the webui: database reads off the event loop (which also frees `/health` from a page's read), abandon and
retry from the Node page, the heavy file page out of v5; D14 to D16 of
`agents/specs/2026-11-04-v5-release-readiness.md`, its own Discuss and Spec first.
