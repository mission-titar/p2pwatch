---
paths:
  - "packages/**"
  - "agents/specs/**"
---

# Glossary

The words the code, the docs and the specs share (`.claude/CLAUDE.md`, Naming).

An entry holds what its word means, in a sentence or two of about 40 words at most, and what it is
never called. A threshold, a text or a procedure is no meaning: the code and the specs carry them.

| Word | Means | Never |
|---|---|---|
| `network` | `Network`, a file identity's namespace; eD2k covers Kad | for `ed2k`/`kad`: that is a channel |
| `channel` | one search channel of a client: `ed2k`, `kad` | `network` |
| `connected` | a channel has joined its network (an eD2k server, the Kad DHT) | `on_network` |
| `connectable` | peers can open a connection to it: one of our channels, or a source | `directly_reachable`, `high_id` |
| `client` | a port object driving a P2P client; `client_name` is its configured label | `instance`, a bare `name` |
| `node` | one running p2pwatch, `node_id` | `instance` |
| `file` | a `FileKey`: `network` and `native_id` | a string |
| `native_id` | the network's own file id (MD4 on eD2k) | `ed2k_hash` past the mapper |
| `filename` | a file's name, a string: `latest_filename`, `best_filename`, `known_filenames` | `name`, `file_name` |
| `source` | a peer sharing a file, `SourceKey`; `source_name` its advertised name | a bare `name` beside a filename |
| `source observation` | `SourceObservation`, one source's reading of one of our downloads with its role, a carried one included, and its node, kept in catalog.db; `EarlierSourceObservations` what this node's earlier source observations tell of a source | a file's `observation`; a sharing period, which spans consecutive ones |
| `source server` | `SourceServer`, the server a source is logged on to, its `address` as its network writes one (`ip:port` on eD2k), built only valid: `parse_source_server` gives `None` for any other text | a peer's address, which the catalog never stores |
| `latest source observation` | `LatestSourceObservation`, a source's latest observation under one of its variants: its role, its instant, its session's received bytes; `carried_role` carries its role to a reading in a passing state, `EarlierSourceObservations.of` reduces a source's earlier ones | `last source observation` |
| `reported file` | `ReportedFile`, what the network reports of a file, with no instant: the mapper builds it, a `SearchAnswer` carries it | `observation` |
| `observation` | `FileObservation`, a reported file, its `observed_at`, the instant the crawler learned of it, stamped right before the write, and its node; every catalog read returns it whole, at the size its file was first recorded at | a reported file, `sighting` |
| `cataloguer` | `Cataloguer`, records a reported file as an observation, then has the file evaluator evaluate it again | `record_observation`, which is the Writer's |
| `file evaluator` | `FileEvaluator`, evaluates a file on every filename the catalog knows and records the decisions that changed, built once and shared by the cataloguer and the reevaluation | a decision helper |
| `candidate` | a `FileCandidate`, one name of a file and its metadata, the matcher's input; a `DownloadCandidate` is a file with a download-tier decision | `names` |
| `target` | an episode segment to recover: `target_id`, `TargetSegment`, its `letter` | `segment` for the letter; Kad's keyword target, which is a `kad_word` |
| `tier` | `DecisionTier`, a decision's strength: `catalog`, `notify`, `download`, its `rank` their order, `identifies_target` false for `catalog` alone | `before`, `after`; `retracted`, which is a retraction |
| `retraction` | `Retraction`, a file that no longer matches a target, appended since the catalog has no delete; a file's latest decision for a target, `FileTargetDecision`, is a `DecisionRecord` or a retraction | a fourth tier |
| `coverage` | `TargetCoverage`, how far a target is recovered: its `TargetCoverageStatus`, its best tier and its file count, the decisions whose tier identifies no target left out | `progress` |
| `test coverage` | `TestCoverage`, a module's statements and branches, those its package's test run ran and those its own tests ran: `TestCoverageReader` reads it from `.coverage` | a bare `coverage`, which is a target's |
| `file history` | `FileHistory`, a file as its page shows it: its observations over an interval, its latest one, its known filenames, its current decisions | `file detail` |
| `dated decision` | `DatedDecision`, a file's `FileTargetDecision` with its `decided_at` and its `node_id`, what `record_decisions` writes; apart since the anti-redundancy compares the decision alone | `decision view` |
| `interval` | `Interval`, the stretch of wall-clock time a page reads, resolved from the ends a request asks for | `range`, `period` |
| `sharing period` | `SharingPeriod`, one source's consecutive readings on one file by one node: its first and last reading, the bytes received; a page reads them in a `PeriodWindow` | `source range` |
| `catalog entry` | `CatalogEntry`, a file as a listing shows it: its latest observation, its current decisions | `file row` |
| `known source` | `KnownSource`, a source with a user hash as the sources list shows it: its latest `source_name`, its latest reading, its file count | `source row` |
| `source under name` | `SourceUnderName`, a source under one `source_name` it carried: its latest reading and its file count under that name | `source row` |
| `source history` | `SourceHistory`, a source as its page shows it: a page of the source under each of its names, its sharing periods over every file, their files' best filenames | `source detail` |
| `source name history` | `SourceNameHistory`, a `source_name` as its page shows it: a page of the sources under it, its sharing periods without a user hash, their files' best filenames | `name detail` |
| `search text` | `search_text`, the text a listed name must contain, or a listed source's hash prefix | `query`, which is SQL's |
| `condition` | a named matcher of the policy (`conditions:`) | a word of a text |
| `word` | a piece of normalized text | `token` |
| `condition expression` | `ConditionExpression`, an `all`, `any` or `not` over conditions: a rule's body, a composite condition or an inline operand | a bare `expression`, a regular expression's |
| `reevaluation` | evaluating every file of the catalog again under the current policy, a pass of `CatalogReevaluator` at each start, which `ReevaluationReported` reports | `backfill` |
| `tracked` | a download with a row in `downloads`, whatever its state: `TrackedDownload` | `downloaded`, `active` |
| `download status` | `DownloadStatus`, a download as its client lists it: its bytes, its `completed` signal, its `WaitingReason` or `FailureReason` | a tracked download, which is ours |
| `node state` | `NodeState`, what a node holds of its own: its identity, its tracked downloads, its search backoffs | `node info` |
| `query answer` | `QueryAnswer`, a console query's columns and first rows, each cell as text; `QueryFailure` when it gave none | `result` |
| `response model` | what a driving port returns, named from its use case's verb: `FileListing`, `NodeDescription` | `result`, `view` |
| `view model` | a `<Thing>ViewModel`, what a webui template renders, its values already text | `view` |
| `wake` | `Waker` wakes the job waiting on a `WakeSubject` | `signal`, `nudge`, a string subject |
| `shutdown request` | whether the crawler's shutdown was requested: `ShutdownRequestWriter` requests it, `ShutdownRequestReader` reads it and waits until it is | `control` |
| `fake` | a double that behaves as its port promises: a store reads back what it was written, a clock moves | a stub or a spy, which keep the `Fake` prefix for now |
| `stub` | a double whose reads return what its test gave it, whatever was written: `FakeSourceObservationStore` | a fake |
| `spy` | a double that keeps the calls it receives for its test to read: `FakeNotifier` | a fake |
| `contract` | a port's promise as a test suite: `<Port>Contract`, run by a `Test<Implementation>` subclass per implementation | an adapter's error mapping |
| `store` | one object implementing a `<Thing>Writer` and its `<Thing>Reader` over one state, the reader reading what the writer wrote: a fake's is `Fake<Thing>Store` | a fake for each port of the pair |
| `record`, `set` | a `Writer`'s two verbs: `record_` adds a fact and leaves the earlier ones (an observation, a decision, the node id written once), `set_` replaces a current value | `write_`, `save_`, `mark_`, `publish` |
| `status reading` | `StatusReading`, a client's status at one read, its `status` `None` when its API did not answer; a `PublishedReading` is one `InMemoryStatusReadingStore` holds, with its `published_at` on the monotonic clock | a source's reading |
| `first useful`, `reappeared` | a source's two alerts | `new`, `useful again` |
| `audience` | who a notification is for: `community`, `operations` | `tag`, `channel` |
| `event dispatch` | `EventDispatch`, the callback a step dispatches its events through, such as a decision recorded or an alert opened: `ObservabilityDispatcher.dispatch` in the composition, the spy `FakeEventDispatch` in the tests | `observability_dispatcher`, the dispatch step's name |
| `notification` | `Notification`, what a `Notifier` sends each service of an audience, carrying its node: to the operations, a `RelayedLogLine`, an event's log line and the `detail` it may have; to the community, a typed kind the notifier writes out (`TierRise`, `SourceAlert`, `CompletedDownload`) | a log line, which an operations notification only relays |
| `node metric` | a measurement of the node's own running, such as the searches done or the free disk, which Prometheus reads: a `NodeCounter` or a `NodeGauge` names one, with its description and its label class; `NodeMetricSample` is one series and its value | a bare `metric`; a file's or a source's figures |
| `health state` | `HealthState`, a dependency's state of health, as one rule sees it: healthy at first, then failing or healthy again | `status`, a client's |
| `health rule` | `HealthRule`, judges a dependency's health from its latest checks, such as "aMule does not answer": failing once it detected its case `in_a_row` checks in a row, healthy again once it did not as many in a row | a health `condition` |
| `detected` | what a rule saw or not at one check, the boolean `NodeHealth.record` takes; a rule counts them in a row | `failure`, `success`, `outcome`, `problem` |
| `external dependency` | `ExternalDependency`, something the node depends on and does not control, its health judged by its rules: the aMule client, one of its channels, its download disk, a notification service | `component`, `unit`, `service` |
| `outage` | something failing outside the program, such as aMule not answering or Kad off its network: a rule of an external dependency failing tells it | a bug, which is our code's |
| `health alert` | `HealthAlert`, an alert and its end, two events named after their subject and rule (`ClientUnreachableAlert`) or after their rule alone (`DiskSpaceLowAlert`, `SendsFailedAlert`), the end's with `Ended`, opened and ended through the node's health; its own key, a value built from its events' fields, which carry only what names its subject and the run's constants | a notification, which an alert's event becomes |
| `open alert` | `OpenAlert`, an alert opened and not yet ended, with the wall-clock instant it opened, as the node's health keeps it for the Node page and `/health` | an `active` or `firing` alert |
| `detail` | `RelayedLogLine.detail`, the fixed second line of an alert's opening or of the start's (`CrawlerStarted`): what the outage costs, where its cause may lie, or that the alerts open before the start are to be read as ended | a cause computed, which the other alerts and the log tell |
| `health transition` | `HealthTransition`, a change of one dependency's state under one rule, such as the aMule client going from healthy to failing, carrying that rule's alert | `event`, the observability's |
| `node health` | `NodeHealth`, the node's health: every check of every dependency comes through it, each change of state logged and its rule's alert opened or ended; every alert opens and ends through it, which keeps the open ones | `recorder`, `registry` |
| `inaccessible path` | `InaccessiblePathError`, a path the filesystem refuses to examine (removed, under a file, behind a directory it cannot search, its name too long): the expected error of `FreeSpaceMeter` and `CatalogFinder` | a raw `OSError` past its adapter |
| `expected error` | `ExpectedError`, an error the code expects from outside, the base of every error a driven port declares: aMule down (`ClientError`), a store refusing a write (`StoreError`) | a `declared failure` |
| `bug` | an exception nobody expected: anything an iteration raises but an `ExpectedError` | an `unexpected error`, a `failure` |
| `bugs rule` | `BUGS`, the health rule the supervisor judges each job by, on its own iterations, an iteration detected once it met a bug; never a rule of an external dependency, its alert `JobBugsAlert` naming the job | a failures rule; a channel's bugs, which are its jobs' |
| `searches failed` | `SEARCHES_FAILED`, a channel's health rule, detected at a search the network refused (`SearchFailedError`); a search that never reached the network, its client unreachable or our password refused, records nothing | a search's bug, which the supervisor counts on its job |
| `password refused` | `PASSWORD_REFUSED`, the aMule client's health rule, detected at a status reading amuled refused our password (`ClientAuthError`); an unanswered reading records nothing | a bug; a `wrong password`, `auth failure` |
| `sends failed` | `SENDS_FAILED`, a notification service's health rule, detected at a send the service refused or that outlasted `notification_timeout_seconds`; a bug of the notifier records nothing | a send's bug, which the supervisor counts on the notifier's job |
| `notification service` | `NotificationService`, one service the notifier sends to, one per configured URL, named by its URL's scheme and its audience (`discord community`), never by its URL, which carries a webhook's token | an `ExternalDependency`, which is its dependency; a bare `service` outside the notifier's own API (`services()`, `notify(service, ...)`) |
| `notification outbox` | `NotificationOutbox`, the notifications left to send, in memory only, one entry per notification and service (`PendingNotification`), which the dispatcher leaves and the notifier's jobs send | a queue, a buffer |
| `notifier's job` | `NotificationSender`, the job sending one notification service's entries of the outbox and recording on that service's dependency how each send ended; one per service, so that a service that never answers holds no other | the dispatcher, which only leaves a notification |
| `notification refused` | `NotificationRefusedError`, the expected error a `Notifier` raises when a service refuses a send, such as a Discord webhook answering 404 | a timeout, which the notifier's job reads alone |
| `config problem` | `ConfigProblem`, one problem of a config file: the file, the key or none, the message | a refusal, an error |
| `schema` | a pydantic model of a config file as written, in the config adapter only: `CrawlerConfigSchema` | the domain object it builds |
| `error_label` | the label a parser prints in its errors | `what`, `label`, `field` |
| `wall clock` | `WallClock`, the UTC time of day: every stamp a row, an event or a display carries | an interval or a deadline kept in memory |
| `monotonic clock` | `MonotonicClock`, its `MonotonicInstant`s: every interval and deadline kept in memory; `p2pwatch_amule`'s only sleeps | a stamp, anything persisted |
| `ticker` | `Ticker`, calls back every period while a long synchronous operation holds its thread, for a progress line; `ThreadingTicker` waits on a thread of its own, since the operation holds the event loop | a `MonotonicClock` sleep, which runs on that loop |
| `backoff saver` | `BackoffSaver`, sets the backoff every search shares in its store after each search that changed it, so a node restarted while Kad refuses its searches waits out what is left of Kad's backoff | `BackoffRegistry`, which holds the backoff in memory |
| `latest search start` | `LatestSearchStart`, when a client last started a search in one scope of a channel, kept in `local.db` so that a client built anew waits out the spacing: the scope `''` for all of eD2k, a Kad word on Kad | `last search start`; a bare `scope`, without its channel |
| `persisted wait` | a wait that survives a restart: its start on the wall clock and its duration, clamped by `remaining_wait` when the node meets it again | a deadline persisted alone |
| `own tests` | a module's own tests: the test files named after it, in the directory mirroring its own (`tests/a/test_b*.py` for `src/<pkg>/a/b.py`) | a test that runs the module in passing |
| `claim` | one of our OpenVEX `not_affected` statements: an advisory id and its justification; `read_claims` returns a VEX file's justifications by advisory id; a `ClaimProblem` is what a check finds wrong with an advisory's claims, its message worded once | `statement` past `OpenVexReader`; `violation` for a `ClaimProblem`, which may contradict no premise |
| `premise` | the falsifiable fact a claim rests on: an image premise holds of an image's SBOM, its descriptor in `PREMISES`; a code premise holds of our code, a code rule checks it | the claim itself |
| `code rule` | the ast-grep rule that checks one code premise, in `packages/vex_checks/ast-grep/rules/`, its id the advisory id of the claim it backs; `poe vex-code-claims` scans them | a gate rule of `ast-grep/rules/`, which checks a code pattern |
| `circle` | one of a hexagon's four concentric parts, read from the path: `domain`, `application`, `adapters`, `composition`; `application`'s `ports`, `use_cases`, `steps` and lifecycle are tach's layers inside it | `layer`, tach's word |
| `hexagon` | one application, its core and its adapters, which never imports another hexagon; `p2pwatch` is one | a package |
| `driving` | the side that calls the core: a driving port is what a use case offers, a driving adapter calls it (the command line, the webui) | `primary`, `inbound` |
| `driven` | the side the core calls: a driven port is what the core needs, a driven adapter implements it (SQLite, amuleapi) | `secondary`, `outbound` |
| `use case` | an operation called from outside through a driving port, in `application/use_cases/`: `ValidateConfig` | `service`, `interactor` |
| `step` | a piece of the program the composition builds, behind no driving port: a class in `application/steps/`, one per module, `NodeIdResolver` | a use case |
| `job`, `iteration` | `Job`, a task the node repeats: a wait, then an iteration, again, such as `StatusWatcher` reading aMule's status; each job computes its wait from its own state, the first iteration's included | a `loop`; an asyncio `Task`; a CI job |
| `supervisor` | `Supervisor`, takes the iterations of the jobs of its list until the shutdown is requested, an iteration that raises or outlasts its time limit failing alone, and judges each job's bugs under the `bugs rule` | `LoopSupervisor` |
| `watched activity` | `WatchedActivity`, what the stall watch watches the progress of: the crawl on one channel of a client (`WatchedCrawl`) or, on a node that downloads, the downloads on a client (`WatchedDownloads`); `ActivityProgress` keeps each one's latest progress | an external dependency |
| `stall` | a watched activity without progress for `health.no_progress_alert_after_seconds`, whose alert its client's `StallWatch` opens through the node's health | a download making no progress |
| `time limit` | the longest a job's iteration may last, the bounds on its path plus a margin (`AmuleJobTimeLimits` for the jobs over the client); a `SupervisedJob` is a job and its limit, an iteration past it cut as a bug (`IterationTimeoutError`) | a `timeout`, a request's; a `deadline`, the shutdown's |
| `webui thread watch` | `WebuiThreadWatch`, the job that looks whether the webui's thread still runs and relaunches an ended one, which counts as a bug of the watch | `liveness`; a health check, which an HTTP endpoint answers |
| `served webui` | `ServedWebui`, the webui serving on its latest thread, each built anew with its own app and read connections, which its watch relaunches | `UvicornServerThread`, one of its threads |
| `loop watchdog` | `LoopWatchdog`, stops the crawler with every thread's stack on stderr once its event loop has not turned for a while, so that Docker starts it again; `FaulthandlerExitTimer` sets `faulthandler`'s timer again at each beat of the loop | a `heartbeat`, which is its beat; the shutdown's bound, a `deadline` |
| `last-resort exit` | the process's exit with every thread's stack, exit 1, a margin past the shutdown's deadline, whatever holds it, which `FaulthandlerExitTimer.exit_after` sets on `faulthandler`'s one timer as soon as the stop is decided, and only the process's end cancels | the shutdown's `deadline`, which cuts only what awaits; Docker's kill |
| `lifecycle` | the program from its start to its stop, which the composition runs: `CrawlerLifecycle`, `PortSyncLifecycle`, behind no driving port | `app` |
| `composer` | `ProcessComposer`, `CrawlComposer`, `ReadingComposer`: a composition's object building the node's objects of one lifetime, the process's, the crawl's or a reading thread's of the webui, each once, at its first read, from the longer-lived ones it receives; the process's makes every adapter a test replaces | `wiring`, `container`, `locator` |
| `micros` | an integer of microseconds: an instant counts from the epoch; a column holding one is named `<x>_micros` too | a bare `_at` on an `int`, a column's included |
| `id`, `db`, `sql`, `url`, `api`, `json`, `ecid`, `mib`, `iso`, `min`, `max`, `conf`, `argv`, `env`, `cwd`, `uid`, `gid` | the abbreviations allowed (`conf`: aMule's `amule.conf`; `argv`, `env`, `cwd`: what a `__main__.py` reads of its process; `uid`, `gid`: POSIX's user and group ids) | `dir` for `directory` |
