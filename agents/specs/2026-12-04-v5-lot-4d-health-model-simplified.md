# v5 lot 4d: the health model simplified

Tier Spec, lot 4d of `agents/specs/2026-11-04-v5-release-readiness.md`. It revises lot 4c's health model
(`agents/specs/2026-11-25-v5-lot-4c-what-the-operator-sees.md`) after the operator's critique of lot 4, settled on
2026-12-03 and 2026-12-04, then in this lot's Discuss on 2026-12-04. The facts are measured at `95001672` (appendix C).

## 1. In short

Lot 4 made a bug fail its turn alone, then went further: the supervisor rebuilt an object whose work kept meeting bugs,
left it unrepaired after three rebuilds, and restarted the crawler once a whole function was lost. No observed need asks
for that machinery, and it stops a whole client on one work's bug. This lot removes it: a work whose bugs keep coming
opens its own alert, and the others run on. Around it, the alerts become simpler to key, to name and to read,
`/health` tells the node's health, the outbox stays in memory, "node online" says the alerts are reset, two durations
become settings, and a Docker suite plays real outages. The code lot 4 left is cleaned up: tests on events rather than
texts, contracts of the client ports, the composition in named steps, the glossary rewritten as definitions.

## 2. What the operator will see

- An alert when one work keeps meeting bugs, naming the work; no crawler restart, no "still failing after 3 rebuilds".
- A webui whose thread died, relaunched within a minute.
- `/health` failing, and `docker compose ps` showing `unhealthy`, while any alert is open, the alerts listed.
- No alert for a Low-ID node or a firewalled Kad: the dashboard still shows `Connectable: no`.
- An alert ending after as many good checks in a row as bad ones opened it: "amuled reachable again" at 3 min, not 9.
- "node online" saying that the earlier alerts are reset.
- The notifications left at an abrupt stop lost, as in v4; no `local.db` alert.
- Two optional settings, `health.client_status_interval_seconds` and `health.no_progress_alert_after_seconds`.
- A download poll interval of 5 minutes or more, a no-progress delay shorter than the search backoff allows, or a
  keyword listed twice, refusing the start.
- The download disk's alert naming its client; a notification service that times out alerted as one that refuses.

Every exact text is in appendix D, for lot 7's operator pages.

## 3. Decisions

The decision ids continue lot 4c's.

### The health model

- **D48. No object is rebuilt and the crawler never restarts itself: a work whose turns keep meeting bugs opens its
  own alert, and the others run on.** *The rebuilds answered a state gone wrong that no node ever showed, and one
  search's bug stopped the whole client three times; an alert lets the operator decide.* Blocks 50, 70, 90.
- **D49. The webui's thread, found ended by its watch, is relaunched in the process.** *The webui is the one object
  nothing else repairs, and its relaunch touches nothing but itself.* Block 80.
- **D50. Every health rule fails after N checks in a row and recovers after N in a row, each part starting healthy.**
  *One count both ways reads at a glance, and the unknown state at start only produced log lines.* Block 10.
- **D51. The "not connectable" alert is removed.** *Low-ID is the default state, not an outage, and its alert would
  hold `/health` failing for good; the dashboard and the metrics still show it.* Block 20.
- **D52. An alert is its own key, a value built from its fields; the download disk names its client, and a keyword
  listed twice refuses the start.** *A free-text key let two subjects swallow each other's alert in silence; two
  values built from fields are equal only for the same subject, two works of one keyword being the one case left.*
  Blocks 30, 50. (Corrected: `dedupe_keywords` already searched a keyword listed twice once, so no two works shared a
  keyword; the refusal replaces that silent dedupe, removed in block 50: option A, the operator, 2026-12-05.)
- **D53. Every alert's two events are named `<subject><condition>Alert` and `<subject><condition>AlertEnded`.** *Nine
  pairs had no common form, so no name said that it opens or ends an alert.* Block 40. (Corrected: named after their
  subject and condition, or after their rule alone, `DiskSpaceLowAlert`, `SendsFailedAlert`: the operator,
  2026-12-05.)

### What the operator reads

- **D54. `/health` answers 503 while any alert is open, listing each by its first line, and 200 otherwise.** *It then
  tells the node's health as the Node page does, with no filter on the kind of alert.* Block 60.
- **D55. The notification outbox lives in memory only.** *Its persistence saved only a notification caught by a stop,
  a loss never observed, at the cost of a store, a rule, a dependency and a table.* Block 100.
- **D56. "node online" carries a fixed second line, "alerts reset".** *An alert open before a restart never ends in
  Discord, and this line tells the operator to read it as ended.* Block 110.

### The settings

- **D57. Two optional settings in a new `health:` section: `client_status_interval_seconds`, 60 by default, and
  `no_progress_alert_after_seconds`, 900 by default.** *The Docker suite shortens them, and a setting read, bounded
  and documented like the others keeps one rule for the config.* Block 120.
- **D58. `download.poll_interval_seconds` is refused from a third of `no_progress_alert_after_seconds`, the latter
  under twice the search backoff's longest wait, and every cross-key problem is reported, not the first alone.** *A
  delay that a healthy round or a refused channel's wait can reach opens and ends a stall alert in a loop, and the
  operator fixes every cross-key problem in one start, as every per-key one already is.* Block 120.

### The proofs and the code

- **D59. A Docker suite plays three outages on the assembled stack: amuled stopped then started, an operations service
  refusing our sends, the disk floor crossed then left; it reads the alerts a gotify server received.** *Every failure
  path was proven by unit tests alone; gotify refuses a wrong token as a revoked webhook does.* Block 170.
- **D60. A step's tests check the event it dispatches; the texts are checked by the policy's tests, the rendering's and
  one end-to-end test.** *A reworded alert or a moved threshold no longer edits ten test modules.* Block 130.
- **D61. Each of the four client ports has a contract, the line between an outage and a bug included, which aMule's
  adapter passes, and every fake too unless exempted by name with its reason.** *The structure test then forces stage
  5's adapters to pass it.* Block 140.
- **D62. The aMule adapter declares the most requests one call sends, which the time limits read and its test drives
  on the worst path.** *A changed reconnection then fails a test instead of cutting turns that read as bugs.* Block 150.
- **D63. The crawler's composition runs in named steps, each receiving what the previous one built.** *The order is
  then carried by the data instead of comments.* Block 160.
- **D64. The glossary's entries become definitions, under rules its head states, and architecture's health sections
  are rewritten around one table.** *A word read as a procedure, and six detection paths were told in two long
  paragraphs.* Block 180.
- **D65. The four migration instruments are repaired and the fault isolation one is retired.** *The release
  candidate reruns them, and the Docker suite now plays what the retired one probed.* Blocks 100, 170.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today, which
each block's test watches first. The tests and commands that hold them: appendix B.

### The health model

- **One search meets a bug three turns in a row.** Its alert goes out and every other work keeps running; the alert
  ends after three turns without a bug. *Today: the whole aMule client is rebuilt, every work stopped.*
- **That search keeps meeting bugs for an hour.** One alert, open all along. *Today: "still failing after 3
  rebuilds", then the crawler restarts.*
- **Opening that alert raises.** Only that turn fails. *Today: the whole supervision stops.*
- **The webui's thread dies.** It is relaunched within a minute. *Today: the supervisor rebuilds the webui.*
- **amuled stops answering, then answers again.** The alert after 3 unanswered readings (2 min), its end after 3
  answered ones (3 min). *Today: the end after the ninth answered reading.*
- **A link that drops for 3 minutes, then holds for 3, over and over.** An alert and an end at each cycle. *Today: one
  alert for the whole time.*
- **A start where every part is healthy.** No health line in the log. *Today: up to 11 "unknown to healthy" lines.*
- **A node in Low-ID for 10 minutes.** No alert. *Today: "not connectable for 5 min".*
- **The download disks of two clients both low** (in a test: the node has one client). Two alerts. *Today: the second
  is swallowed by the first.*

### What the operator reads

- **`/health` while amuled is down.** 503, the alert named in the answer. *Today: 200.*
- **`/health` with no alert open.** 200, as today.
- **A restart with notifications not yet sent.** They are lost, without an alert. *Today: sent from `local.db` after
  the restart.*
- **`local.db` after the first start.** No `pending_notifications` table. *Today: the table.*
- **Any start.** "node online", then the line "alerts reset". *Today: "node online" alone.*
- **A notification service that never answers.** "... does not take our notifications". *Today: "... refuses our
  notifications", which reads as a refusal.*

### The settings

- **`health.client_status_interval_seconds: 2`.** amuled is read every 2 s, and its alert says "unreachable for
  4 s". *Today: refused as an unknown key.*
- **`health.no_progress_alert_after_seconds: 120` with the deploy template's backoff.** The start is refused, naming
  the key: a refused channel can wait longer than that between two searches. *Today: unknown key.*
- **The same with `search.backoff.cap_seconds: 30`.** Accepted; a channel without progress alerts after 2 min.
- **`download.poll_interval_seconds: 300`.** The start is refused, naming the key. *Today: accepted.*
- **A keyword listed twice.** The start is refused, naming the key. *Today: accepted, the keyword searched twice.*
  (Corrected: today the keyword is searched once, `dedupe_keywords` dropping the repeat in silence; the refusal kept
  and `dedupe_keywords` removed in block 50: option A, the operator, 2026-12-05.)
- **Two cross-key problems in one config.** Both reported. *Today: the first alone.*

### The proofs and the code

- **The Docker suite stops amuled, then starts it.** gotify receives its alert, then its end; `/health` lists it, then
  no longer. *Today: no such suite.*
- **The Docker suite gives a service a wrong token.** The other service receives its alert.
- **The Docker suite fills the disk past its floor, then frees it.** gotify receives the disk's alert, then its end.
- **An alert reworded.** The policy's test fails, the step tests still pass. *Today: up to ten test modules fail.*
- **A client adapter that lets an HTTP error through.** Its contract fails. *Today: nothing fails.*
- **The aMule adapter's worst call.** A test counts its requests, equal to the declared most. *Today: never counted.*
- **The four migration instruments.** They run to their end, every check passing. *Today: they fail at their import or
  on the schema.* (Corrected: each passes as its control expects, the negative one catching its 14 planted shifts and
  `compare.py` on `v4_create.py`'s synthetic bases reporting the two rows it plants; `compare.py` on the operator's data
  and `crawl_with_trim.py`'s crawl need a copy of the node and a compose stack, not run by block 100.)

### What must not change

- The matching decisions on the real catalog: none differs.
- `deploy/matcher.yml`, unchanged and valid.
- The community notifications.
- A bug failing its turn alone, its work waiting at least 60 s before the next.
- A turn cut at its time limit, counted as a bug.
- The loop watchdog's exit on a frozen loop.
- At the release candidate: a healthy node sends no alert during an hour of searches.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/symmetric-health-rules` | N in a row both ways, no unknown state (the spec in its first commit) | 400 lines, 17 files |
| 20 | `refactor/not-connectable-alert-removed` | the "not connectable" alert removed | 180 lines, 12 files |
| 30 | `refactor/alerts-keyed-by-value` | each alert its own key, the disk naming its client | 670 lines, 45 files, past the bounds |
| 40 | `refactor/alert-event-names` | one form for the alert events, the sends text | 150 lines, 14 files |
| 50 | `feat/work-bugs-alert` | a work's bugs alert, a keyword listed twice refused | 250 lines, 9 files |
| 60 | `feat/health-on-open-alerts` | `/health` on every open alert | 230 lines, 13 files |
| 70 | `refactor/crawler-restart-removed` | the function lost and the crawler's restart removed | 560 lines, 29 files, removal |
| 80 | `feat/webui-relaunched-by-its-watch` | the webui served by the composition, relaunched by its watch | 200 lines, 8 files |
| 90 | `refactor/object-rebuilds-removed` | the rebuilds removed | 1 900 lines, 50 files, removal |
| 100 | `refactor/outbox-in-memory` | the outbox in memory, its table dropped | 1 050 lines, 38 files, removal |
| 110 | `feat/node-online-alerts-reset` | "node online"'s second line | 80 lines, 8 files |
| 120 | `feat/health-settings` | the two settings, the poll interval refused | 450 lines, 22 files, past the bounds |
| 130 | `test/step-tests-on-events` | the steps' events through a callback, their tests on events | 700 lines, 35 files, past the bounds |
| 140 | `test/client-port-contracts` | the four client ports' contracts | 430 lines, 13 files |
| 150 | `refactor/amule-requests-per-call` | the adapter's requests per call, the real-time margins | 120 lines, 6 files |
| 160 | `refactor/crawler-composition-steps` | the composition in named steps | 300 lines, 2 files |
| 170 | `test/docker-fault-suite` | the Docker fault suite | 520 lines, 7 files, past the bounds |
| 180 | `docs/health-architecture-and-glossary` | architecture's health table, the glossary's definitions | 420 lines, 5 files |
| 190 | `docs/lot-4d-wrap` | closing block | 100 lines, 4 files |

One stack from `main`, 19 blocks, one subject each. The rules change first (10 to 40), then the work's alert (50) and
`/health` (60) come before the removals (70 to 100) they make possible, the webui leaving the rebuilt objects (80)
before the rebuilds go (90); the settings (120) precede the Docker suite (170) that reads them, and the docs (180)
describe the model once it stands. The operator cut the lot by subject rather than by the size bounds (2026-12-04): the
three removals (70, 90, 100) and four subjects (30, 120, 130, 170) pass them; block 30's move of
`NotificationService` and `Audience` is mechanical, 34 of its files. The estimates are a Sonnet agent's, from the files
each row touches at `95001672` (appendix C); each block is measured after committing.

## 6. Limits and scope

### Accepted limits

- One outage can still send several alerts: amuled unreachable sends its own, then a stall per channel and the
  downloads'.
- An outage that comes and goes at the rhythm of its rule opens and ends its alert at each cycle.
- A work's bugs are alerted, never repaired: the operator restarts the node, or reports the bug.
- With the deploy template's single operations service, that service's refusals alert no one.
- A webui whose thread lives but no longer answers is caught by Docker's healthcheck alone.
- A webui thread ending at each relaunch, its port held elsewhere, is relaunched every minute, its alert open.
- A refused start notifies no one; the notifications left at an abrupt stop are lost.
- A crash or a watchdog exit reads as a normal start, "node online" then "alerts reset"; the stacks in the log and
  `docker compose ps` tell it.
- An eD2k channel without a server keeps its alert open, so `/health` fails on the smoke and fault stacks after its
  window; their probes read what does not depend on it.
- A Low-ID node is never alerted, even one meant to be connectable whose forwarded port was lost.

### Dropped

- The refusal of a notification timeout at or above the shutdown deadline: it guarded the function-lost alert sent at
  the stop, which this lot removes, and every service sends at once at the stop.
- The refusal of two clients of one name: the config names no client before stage 5, which takes it (`BACKLOG.md`).
- An outside supervisor restarting the node on a work's alert: taken up if the alert alone proves too little.
- A mark of the previous run's stop in `local.db`, to tell an unexpected stop in "node online": a stop requested
  during the copy or the migrations would leave it stale, and it cost a store, a table and a migration (block 110).
- A gate test bounding a glossary entry's length: a word count is a crude proxy for a definition (block 180).

### For lot 5

- The webui's thread is relaunched in the process (D49): the off-loop reads must close their worker threads'
  connections with each thread they relaunch.

### For lot 7 (umbrella D19)

Appendix D.

### Adjacent backlog items

- **v5 release readiness, its sub-entry lot 4d**: implemented here; the closing block deletes it.
- **Lot 5, the webui**: gains the line above in its own Discuss; its `/health` row stays its own.
- **Lot 6, the release chain**: the release candidate that section 4's last item needs.
- **Lot 7, the migration guide and the docs**: appendix D lists what it rewrites.
- **Multi network, stage 5**: the closing block adds the refusal of two clients of one name to its entry (the operator,
  2026-12-04); its adapters inherit the contracts of D61.
- **The in-memory stores without a fake**: implemented in block 130, which rewrites every test module using its two
  fakes (the operator, 2026-12-04); the closing block deletes it.
- **No wait left unarmed in a session**, **test quality**, **mutation testing in the gate**, **a generic way to write
  the tests' stubs and spies**, **contract tests for the fakes of outside systems**: untouched; the event spy of D60 is
  one more spy for the latter's mechanism to replace.

## Appendix A. Design, block by block

Each block's tests are written first, watched failing on an assertion (a stub first, never an import error), then the
code. Each block adds the glossary line of every concept it introduces, corrects the lines it makes false, and removes
those of the concepts it removes, with their `tach.toml` entries; block 180 then rewrites the whole glossary as
definitions.

### Names

| Name | What |
|---|---|
| `HealthRule.in_a_row` | the checks in a row that turn a part failing, then healthy again; replaces `Detections` |
| `<subject><condition>Alert`, `<subject><condition>AlertEnded` | an alert's two events, the subject what it is about and the condition what fails: `ClientUnreachableAlert`, `ClientPasswordRefusedAlert`, `ChannelNotConnectedAlert`, `ChannelSearchesFailedAlert`, `DiskSpaceLowAlert`, `SendsFailedAlert`, `ProgressStalledAlert`, `WorkBugsAlert`, each with its `...Ended` (Corrected: `ServiceSendsFailedAlert` renamed `SendsFailedAlert`, its bare `Service` breaking the glossary's `notification service` row: the operator choosing the rule's own name, as `DiskSpaceLowAlert` is its rule's, over `NotificationServiceSendsFailedAlert`, 2026-12-05) |
| `WebuiThreadWatch`, `webui thread watch` | unchanged class, its log name now the glossary's |
| `WatchedFunction` | unchanged: the crawl on a channel or the downloads on a client as their progress is watched, its glossary line no longer leaning on `CrawlerFunction` |
| `EventDispatch` | the callback a step dispatches its events through, `ObservabilityDispatcher.dispatch` in the composition |
| `FakeEventDispatch` | the tests' spy of `EventDispatch`, keeping each event, prefixed `Fake` as the glossary's `spy` row asks for now |
| `<Port>Contract` | `SearchClientContract`, `StatusClientContract`, `DownloadClientContract`, `SourceClientContract` |

### Block 10, symmetric rules

- The spec in its first commit; each lot 4 decision this lot replaces gains its `(Corrected <date>: ...)` mark in its
  own spec, and 4b6's D22 and D23, which 4c replaced, gain theirs (appendix C).
- `WatchedFunction` keeps its name: renaming it would touch every stall module for no reader's gain, and once
  `CrawlerFunction` goes (block 70) the word has that one meaning left.
- `HealthRule(name, in_a_row)`: failing once detected `in_a_row` times in a row, healthy again once not detected
  `in_a_row` times in a row; `Detections`, `recovers_under`, `checks_kept`'s meaning and `HealthState.UNKNOWN` go, each
  part and each work starting healthy.
- The rules keep their opening count: 3 for unreachable, searches failed, sends failed, saves failed and bugs; 6 for
  the channel rules; 1 for the password and the disk. Only the recovery changes.
- **Why** the counts stay: each was set for its own case (6 for "5 min", 1 for "no wait repairs a password"); the
  operator's "3 in a row both ways" is the common case, symmetry the rule.
- **Why** no unknown state: with no recovery window to fill, a part judged healthy until it fails sends nothing more,
  and `unknown to healthy` disappears instead of moving to debug (critique C10).
- Tests: every recovery case moves from the ninth or tenth check to the third (sixth for channels);
  `test_external_dependency.py`'s alternating pattern now changes state at each cycle, the old hysteresis gone by the
  operator's choice; `domain/health/__init__.py`'s example rewritten.

### Block 20, the "not connectable" alert removed

- `CHANNEL_NOT_CONNECTABLE`, its alert and end, `ChannelField`'s `connectable` arm in the alert events, their texts.
- Kept: the status reading's `connectable` field, the dashboard's `Connectable`, `p2pwatch_channel_connectable`.
- `docs/operate.md`'s alert list and `troubleshooting.md`'s Low-ID section are lot 7's (appendix D).

### Block 30, each alert its own key

- `HealthAlert.about` goes: `NodeHealth` keeps its open alerts by the `HealthAlert` value itself, frozen and built from
  its events' fields; `end_alert` takes the alert. The rules hold theirs and the stall watch rebuilds the same value
  from typed fields; the supervisor, whose unrepaired alert carries the works failing at its opening, keeps the alert
  it opened to end it, until block 90 removes it.
- The invariant the key needs, in `HealthAlert`'s docstring and its tests: an alert's events carry only what names its
  subject and the run's constants, never a value that varies from one opening to the next.
- The transition's log line names the part and the rule (`client amuled, unreachable: healthy to failing`), the part's
  name still derived by its factory.
- `download_disk_dependency` takes the client; `DiskSpaceLow` and its end carry `client_name`; the part is named
  `download disk amuled`.
- `NotificationService` and `Audience` move to a module the events can import, so `NotificationServiceSendsFailing`
  and its end carry the service typed; the dispatcher compares services, not their text. The move is mechanical, 34 of the block's files;
  its first commit holds it alone.
- **Why** no `about`: a value equal only for the same subject is the key by construction (Evans' value object); its
  text comes from the policy, as the Node page already renders it.
- Tests: two disks of two clients keep two alerts; the open alert store's contract and `NodeHealth`'s tests on values.

### Block 40, one form for the alert events

- The renames of the names table; `ChannelDegraded`'s field arm gone with block 20. (Corrected: the sends' pair named
  `SendsFailedAlert`, after its rule, by a fix-back: the operator, 2026-12-05; its field `service` renamed
  `notification_service` by the closing block.)
- The sends failed text covers a timeout: `... does not take our notifications` (critique C7, appendix D).

### Block 50, a work's bugs alert

- The supervisor records each work's turns under `BUGS` in its own turn task (a work is held once, so no key); when
  they turn failing it opens `WorkBugsAlert` through the node's health, when healthy again its end. (Corrected: while
  the rebuilds run, a rebuilt object's works get new tasks, so a count kept by the task would restart healthy and
  leave an alert opened before the rebuild unended; the turn task reads the count the rebuilds keep per work name,
  `_SupervisedObject.turns_of`, until block 90 moves it into the task.)
- The opening and the end run inside the turn's boundary: a raise there is logged as a bug of that turn and ends
  nothing else (critique Q3).
- Texts: the work's log name, `a bug at each of its last 3 turns`, then `cause: a bug in p2pwatch, its trace in the
  log` (critique C6); the end `3 turns in a row without a bug`. (Corrected: the second line `cause: see this work's
  lines in the log`, true of a turn cut at its time limit, logged without a trace, and of the webui watch's thread
  ending at each relaunch: the operator, 2026-12-05, a holistic finding.)
- `WorkBugsAlert` carries the work's log name, which holds every field that tells two works apart (`search '{keyword}'
  {client} {channel}`); the config refuses a keyword listed twice, naming `search.keywords`, the one way two works could
  share a name (today they share their bug history too), and a wiring test asserts that the works the composition
  builds have distinct names. (Corrected: `dedupe_keywords` already searched a repeated keyword once, so no two works
  shared a name; the refusal kept and `dedupe_keywords` removed, its module, tests and two call sites: option A, the
  operator, 2026-12-05.)
- **Why** a name and not a typed identity per kind of work, a departure from the critique's M1: seven types would only
  restate each work's fields, which its name already derives from; the config refusal and the wiring test hold the
  uniqueness a type would.
- The rebuilds still run beside it until block 90.
- Tests: the alert at the third bug, the other works' turns going on; the end at the third clean turn; a raising
  opening fails its turn alone.

### Block 60, `/health` on every open alert

- `DescribeHealth` returns every open alert; `/health` answers 503 with one `DOWN` check per alert, named by its first
  line, and 200 with none.
- `deploy/compose.yml`'s comment and `tests/smoke/compose.yaml`'s copy say so.
- The smoke stack has no eD2k server, so its channel alert opens after 6 readings a minute apart and `/health` then
  fails. The smoke's waits for `healthy` and for `/health`'s 200 pass before (its checks 5 s apart, at the start); its
  wiring probe from the aMule container reads `/metrics` instead, whose answer no alert changes. (Corrected: block 60
  reasons the first channel alert to be `ChannelSearchesFailedAlert`, about 2 min in, from the code; not measured.)
- Tests: `test_app.py`'s three cases inverted (an outage and a stall now 503), `test_describe_health.py`.

### Block 70, the function lost and the crawler's restart removed

- `CrawlerFunction`, `CrawlerRestartError`, `CrawlerFunctionLost`, `SupervisedWork.function`,
  `_restart_if_a_function_is_lost`, the lifecycle's `except` and `shutdown_bound`'s restart path, the command line's
  exit 1 on a restart; their texts, tests and glossary entries.
- The lifecycle's proof that a raise disarms the watchdog moves to another raise (the inventory found it tested only
  through a function lost).

### Block 80, the webui relaunched by its watch

- The webui leaves the supervisor's rebuilt objects: the composition starts it, holds the latest served thread and
  stops it at the shutdown; `WebuiRestartable` and its builder go, their start-cut-while-binding guard moving with it.
- The supervisor gains its flat list of works, the webui's watch its first; block 90 moves the others to it.
- `WebuiThreadWatch` takes a relaunch callback; a turn that finds the thread ended relaunches it, then fails as a bug,
  so a thread dying at each relaunch opens the watch's alert at the third. Its time limit covers the start's 5 s.
  (Corrected: the relaunch's join and start, 5 s each, plus the margin: 310 s, block 80.)
- The webui's log lines lose their older models: `webui degraded: the crawler carries on without HTTP` and its sibling
  name what happened instead (critique C9, appendix D); the watch is logged as `webui thread watch` (critique C3).
- Tests: a thread ended then relaunched, the port held elsewhere, the start cut while binding, no webui thread left
  after the stop.

### Block 90, the rebuilds removed

- `Restartable`, `RestartableBuilder`, the two restartables left and their builders, `_SupervisedObject`,
  `build_first`, the rebuild queue and task, `WorksStillFailing` and `WorksHealthyAgain`, the rebuild's fakes and
  contract; about half of the supervisor's 398 lines.
- Every work joins the supervisor's flat list; the composition opens the aMule client once (its `open` already
  tolerates amuled down and a refused password) and pushes its logout on the close stack, in today's order.
- Each work's count of its bugs moves into its own turn task, a work then held once. (Corrected: added, block 50 kept
  it in `_SupervisedObject.turns_of` while the rebuilds run.)
- The behaviour the deleted tests held and that outlives the objects moves: the notifier's sending works.

### Block 100, the outbox in memory

- `SqliteNotificationOutboxStore`, its two ports, contract and fake; `SAVES_FAILED`, `local_database_dependency`, their
  events and texts; the outbox's read-back and `services` parameter.
- `local/0019_drop_pending_notifications.sql`, `copy-before`, drops the table, never shipped in a release (appendix C);
  `docs/migration-4x.md`'s lines announcing it go.
- `empty_the_outbox`'s loop keeps its proof through another alert left by a send (a service's refusals).
- The four migration instruments are repaired against this final `local.db` (appendix C lists what each needs).

### Block 110, "node online"'s second line

- `CrawlerStarted`'s plan gains `alerts reset` as its fixed second line; `detail`'s glossary entry widens to that line.
- **Why** no mark of the previous stop (the critique's A6 c, then dropped by the operator on 2026-12-04): a stop
  requested during the copy or the migrations left the mark stale, so it could announce an unexpected stop that was
  not, and it cost a store, a table and a migration; the log and `docker compose ps` already tell a restart.

### Block 120, the settings

- `health.client_status_interval_seconds` and `health.no_progress_alert_after_seconds`, `_Seconds`-bounded, defaults
  in `domain/config_defaults.py`, read by the status reading, the stall watch's look and delay, and the webui's
  freshness; `STATUS_PERIOD` and `STALL_AFTER` become those defaults.
- The alert texts format a duration under a minute in seconds (`for 4 s`), never `0 min`. (Corrected: any duration
  off a whole minute, `for 90 s` too, block 120.)
- Cross-key: the poll interval at or above a third of the stall delay is refused naming
  `download.poll_interval_seconds`; the stall delay under twice the backoff's longest wait, `cap_seconds` times one
  plus `jitter_ratio` (780 s with the template's 300 s and 0.3), is refused naming
  `health.no_progress_alert_after_seconds`; `cross_value_problems` returns every problem.
- **Why** that floor: it is the reason `STALL_AFTER` was set where it is (`watched_function.py:9`, "a channel refused
  twice in a row stalls not"); the operator chose to refuse below it (2026-12-04).
- `docs/settings.md`: a section per setting, and the bounds table's rows corrected (the poll interval's new bound, the
  shutdown deadline's 25 s).

### Block 130, step tests on events

- The lifecycle and the ten steps that take `ObservabilityDispatcher` take an `EventDispatch` callback instead; the
  composition passes the dispatcher's `dispatch`. `FakeEventDispatch` in `tests/fakes` keeps each event.
- The step tests assert the events dispatched, with their fields; the policy's tests keep every text, apprise's the
  rendering, the wiring tests one text end to end. Literal instants stay, as the operator decided (critique M2), and so
  do the docs' examples.
- One transformation repeated over the 17 modules that use `ObservabilityOverFakes` today.
- `FakeStatusReadingStore` and `FakeNodeMetricStore` go, their tests using `InMemoryStatusReadingStore` and
  `InMemoryNodeMetricStore` themselves, as `.claude/CLAUDE.md`'s rule asks (the `BACKLOG.md` debt entry).

### Block 140, the client ports' contracts

- `tests/contracts/application/ports/driven/{search,status,download,source}_client_contract.py`, stating each port's
  docstrings: an outage raises the port's `ClientError`, never a transport error; a refusal its own error.
- `AmuleApiClient` passes each through a `Test<Implementation>` subclass over `FakeAmuleApiServer`, outages included;
  the six fakes subclass them or are exempted by name with their reason (`FakeTimedSearchClient` bugs by design).
  (Corrected: `FakeNeverSuspendingSearchClient` exempted too; `test_contract_subclasses.py` gains a sixth check, no
  two contracts of one subclass sharing a test or fixture name, the first draft running 15 tests of 18, block 140.)

### Block 150, the adapter's requests per call, the real-time margins

- The adapter declares the most requests one call sends beside its relogin code; `work_time_limits.py` reads it, its
  test and the wiring test's copies go; an adapter test drives the worst path and counts the requests.
- A call that waited behind a login that failed fails with it instead of trying its own, a refused password keeping
  its `ApiAuthError`: the worst call is then 4 requests whatever the concurrency, and every time limit shortens.
  (Corrected: added by the operator on 2026-12-05, a class 2 defect block 150 found: each call queued behind a login
  that never answered tried its own, the n-th waiting n bounds.)
- The two tests on real-time margins (`test_faulthandler_loop_watchdog.py`, the transport's trickle) widen them
  (critique Q4).

### Block 160, the composition in named steps

- `run_crawler` becomes a sequence of named functions, each taking what the previous returned (the databases, the
  observability, the supervision's works, the lifecycle); no comment carries the order.
- The wiring tests stay as they are, the proof that nothing moved.

### Block 170, the Docker fault suite

- A compose file beside the smoke stack's adds a `gotify/server` service (pinned) and a `crawler.yml` with two
  operations services, `gotify://gotify/${GOTIFY_TOKEN}` and one with a wrong token; short `health` settings; the
  downloads on a small tmpfs with a floor inside it.
- The start order: gotify up first; the test creates an application through gotify's API (`POST /application` with the
  admin's basic auth, its answer's `token`, gotify's published API) and passes it to the core as `GOTIFY_TOKEN`, which
  the core's environment gains and the config interpolates; then the core and amuled start.
- Three tests under `compose_integration`: `s6-svc -d` then `-u` on amuled (its alert then its end in gotify, `/health`
  listing it then no longer); the wrong token's alert received by the other service; a file filling the floor then
  removed (the disk's alert then its end). Each reads gotify's messages and ignores the channel alerts the stack holds
  open without an eD2k server.
- `agents/reference/2026-11-04-v5-audit-instruments/fault-isolation/` retired, a line in its folder pointing to the
  suite.

### Block 180, architecture and glossary

- `docs/contributing/architecture.md`'s health sections rewritten around one table: what is detected, by what, after
  how many, and its outcome (an alert, the webui relaunched, the watchdog's exit); `domain/health/__init__.py`'s
  header corrected.
- The port-sync section's line naming the Low-ID alert (`architecture.md:749`) corrected too. (Corrected: added, found
  by block 20 outside the health sections.)
- The glossary's head states what an entry holds: what the word means, in a sentence or two (about 40 words at most),
  and what it is never called; no threshold, no text, no procedure, which the code and the specs carry.
- Every entry those rules exclude is rewritten: lot 4's, and the two older ones over 40 words (`node metric`,
  `notification`).
- **Why** no gate test: a word count is a crude proxy for a definition, and the operator chose to frame the rules
  instead (2026-12-04).

### Block 190, closing

- The holistic review's findings, `BACKLOG.md` (lot 4d deleted, stage 5's entry), the handoff.

## Appendix B. Acceptance, in detail

Each item of section 4 is held by a test the block writes, named in its pull request's report, which first asserts the
item's italic "today" and is watched failing; the Docker items by `uv run pytest -m compose_integration --no-cov` in
`packages/crawler`; the instruments by their own commands in their folders.

What must not change, and what holds it, each test unchanged by the lot:

- The matching decisions: the umbrella's comparison on the operator's catalog, 0 differ.
- `deploy/matcher.yml`: `git diff --stat` empty, `python -m p2pwatch validate-config` passing.
- The community notifications: `test_apprise_notifier.py`'s rise, completed download and source tests, and
  `test_policy.py`'s community cases.
- A bug failing its turn alone: `test_supervisor.py::test_a_bug_fails_its_turn_alone_logged_with_its_trace` and
  `::test_two_turns_of_a_work_meeting_a_bug_at_once_are_never_closer_than_60_s`.
- A turn cut at its time limit:
  `test_supervisor.py::test_a_turn_still_running_at_its_time_limit_is_cut_as_a_bug_and_its_work_goes_on`.
- The loop watchdog: `test_faulthandler_loop_watchdog.py::test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack`.

## Appendix C. Facts

Measured at `95001672`, 2026-12-04.

- **The removal** (`git grep -l -w` over the removed symbols, `wc -l`): 7 src modules (266 lines) and 9 test modules
  (1 519 lines) deleted whole for rebuilds, function and restart; 3 src (248) and 4 test (389) for the persisted
  outbox; about half of the supervisor's 398 lines go (its AST: `_SupervisedObject` 99 lines, the rebuild, restart
  and close members 81, their constants and helpers 16).
- **The rules** (`git grep -n 'HealthRule(' -- packages/crawler/src`): 9; failing at 3, 6 for the two channel rules,
  1 for the password and the disk; every recovery "under 2 in the last 10" but the password's and the disk's.
- **`HealthState.UNKNOWN`** (`git grep -n HealthState.UNKNOWN`): read only as the initial state.
- **The keys** (`git grep -n 'about='`): 12 src sites; the disk's part named `download disk` for every client.
- **Low-ID**: `docs/troubleshooting.md:113`, "Low-ID est l'état normal par défaut"; `docs/operate.md:276`, its alert
  after 5 minutes.
- **`pending_notifications`**: `local/0017`; `git tag --contains` of its commit is empty, v4.1.0's local migrations
  ending at `0005`; `docs/migration-4x.md:204-207` announces it.
- **The settings**: `cross_value_problems` returns one problem at most; `STATUS_PERIOD` also feeds
  `is_reading_fresh`, read by the webui; the texts divide by 60 with `.0f`.
- **Keywords**: no check refuses a keyword listed twice (`grep -n -i 'duplicate\|unique'` over the config schema:
  none).
- **The dispatch** (`git grep -n 'observability_dispatcher: ObservabilityDispatcher' -- packages/crawler/src`): the
  lifecycle and ten steps take it, plus two composition sites; 17 test modules use `ObservabilityOverFakes`.
- **The client ports**: `SearchClient`, `StatusClient`, `DownloadClient`, `SourceClient`, no contract; six fakes;
  `tests/test_contract_subclasses.py` binds every implementation of a contracted port.
- **Requests per call**: `_REQUESTS_PER_CALL = 6` in `composition/work_time_limits.py`, copied by two tests; no
  adapter test counts them.
- **gotify**: `docker manifest inspect gotify/server:latest` lists `amd64` and `arm64`; apprise 2.1.0's
  `gotify://{host}[:{port}]{token}` returns False on any non-200.
- **The glossary**: 113 entries, 25 definitions over 40 words (`node metric` and `notification` older than lot 4), 7
  entries of removed concepts, `supervisor` rewritten.
- **The instruments**: `schema-migrations/main_check.py` and `main_check_negative.py` (the fingerprint store, the local
  table set, the opener's signature); `migration-e2e/compare.py` (`user_version == 15`, the local table set);
  `migration-e2e/crawl_with_trim.py` (`webui_port`, `exclusive`); `fault-isolation/` imports removed modules.
- **The decisions replaced**: 4b's D2, D5 (the "not connectable" alert kept) and D13; 4b6's D20, D21, D22, D23, D24,
  D26, D27, D28, D29, D32, D33, D34; 4c's D42, D38's 15 minutes as a default, D47 extended by D56. (Corrected: 4b6's
  D26 and D27 added, the rebuilds and the crawler's restart that D48 removes, found by block 10.)

## Appendix D. For lot 7, and every text

### The alerts

| Alert | Opens | Second line | Ends |
|---|---|---|---|
| A work's bugs | `search 'keroro' amuled ed2k: a bug at each of its last 3 turns` | `cause: see this work's lines in the log` (Corrected: `cause: a bug in p2pwatch, its trace in the log` replaced, false of a turn cut at its time limit and of the webui watch's port held elsewhere: the operator, 2026-12-05) | `search 'keroro' amuled ed2k: 3 turns in a row without a bug` |
| A service's sends | `discord community does not take our notifications` | `impact: the notifications sent to it are lost` | `discord community takes our notifications again` |
| The disk | today's text, the client first: `amuled download disk low: ...` | unchanged | `amuled download disk above its floor again` |
| Durations under a minute (Corrected: any duration off a whole minute, `90 s` too, block 120) | `amuled unreachable for 4 s` | unchanged | unchanged |

Removed: `not connectable for 5 min` and its end; `client amuled: ... still failing after 3 rebuilds` and `every work
healthy again`; `the crawl lost: every search failing after 3 rebuilds` and `impact: the crawler restarts`;
`notifications not saved in local.db` and `notifications saved again`; the log's `restarting client amuled: bugs in its
works` and `unknown to healthy`.

### The other texts

- `🟢 node online (download on)`, then `alerts reset`.
- `/health`: `{"status": "DOWN", "checks": [{"name": "amuled unreachable for 2 min", "status": "DOWN"}]}`, or `{"status":
  "UP", "checks": []}`.
- The log: `webui thread watch` for the watch; the webui thread's end and its relaunch, no `degraded`.

### For the operator pages

- `/health` and `docker compose ps` failing under any alert (`operate.md:382`, `troubleshooting.md:83`, `install.md`).
- No alert for Low-ID (`troubleshooting.md:113`, `operate.md:276`, `high-id.md:49`, `migration-4x.md:145`); every end
  after as many good checks as bad. (Corrected: `high-id.md` and `migration-4x.md` added, found by block 20.)
- A work's bugs alert and its remedy: restart the node, report the bug (critique C6).
- No crawler restart on a lost function; the webui relaunched in the process.
- "node online"'s second line; a crash or a watchdog exit told by the log and `docker compose ps` alone.
- The two `health` settings and the poll interval's bound (`settings.md`, written by block 120); in
  `migration-4x.md`, a 4.x config whose poll interval is 300 s or more now refused. (Corrected: the migration guide's
  line added, found by block 120.) Refused too, a 4.x config listing a keyword twice, and one whose backoff's longest
  wait passes half the stall delay (`search.backoff.cap_seconds` above 346 s at the shipped jitter of 0.3, above 450 s
  without): lower `search.backoff.cap_seconds` or raise `health.no_progress_alert_after_seconds`. (Corrected: both
  added by the closing block, the keyword's from the operator's option A, the backoff's found by the holistic review.)
- A second operations service, or an outside watch of `/health`, so that a failing service does not leave the node
  mute (critique A3).
- Several alerts per outage, without the "four at most" (critique A5).
- Critique C1's gaps but the deadline's row, which block 120 corrects: `factor` and `jitter_ratio`'s bounds, a
  notification lost "only" at the process's death.
