---
paths:
  - "packages/**"
  - "agents/specs/**"
---

# Glossary

The words a reader would misread without their row (`.claude/CLAUDE.md`, Naming): one the project
could read in several meanings, the row fixing one, or a coined term kept since nothing plainer says
it. A class name already says what it is, and calls for no row.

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
| `observation` | `FileObservation`, a reported file, its `observed_at`, the instant the crawler learned of it, stamped right before the write, and its node; every catalog read returns it whole, at the size its file was first recorded at | a reported file, `sighting` |
| `variant` | the values a file's or a source's observations repeat, stored once in `observation_variants` or `source_variants` and found again by their `content_hash`; an observation's row holds its variant's id, its instant and a count | a compose variant, direct or VPN, which is the deployment's |
| `candidate` | a `FileCandidate`, one name of a file and its metadata, the matcher's input; a `DownloadCandidate` is a file with a download-tier decision | `names` |
| `target` | an episode segment to recover: `target_id`, `TargetSegment`, its `letter` | `segment` for the letter; Kad's keyword target, which is a `kad_word` |
| `tier` | `DecisionTier`, a decision's strength: `catalog`, `notify`, `download`, its `rank` their order, `identifies_target` false for `catalog` alone | `before`, `after`; `retracted`, which is a retraction |
| `coverage` | `TargetCoverage`, how far a target is recovered: its `TargetCoverageStatus`, its best tier and its file count, the decisions whose tier identifies no target left out | `progress` |
| `test coverage` | `TestCoverage`, a module's statements and branches, those its package's test run ran and those its own tests ran: `TestCoverageReader` reads it from `.coverage` | a bare `coverage`, which is a target's |
| `interval` | `Interval`, the stretch of wall-clock time a page reads, resolved from the ends a request asks for | `range`, `period` |
| `condition` | a named matcher of the policy (`conditions:`); a `ConditionExpression`, an `all`, `any` or `not` over conditions, is a rule's body, a composite condition or an inline operand | a health rule's case; a bare `Condition` class, `threading.Condition`'s name; a bare `expression` for a `ConditionExpression`, a regular expression's |
| `word` | a piece of normalized text | `token` |
| `Kad word` | Kad's key for a keyword search, `kad_word_of`: its first word of 3 UTF-8 bytes or more, lowercased; the searches on one Kad word are spaced apart, and Kad refuses a Kad word still on its search list | a `keyword`, the whole text searched; Kad's own `target`, which is an episode segment here |
| `reevaluation` | evaluating every file of the catalog again under the current policy, a pass of `CatalogReevaluator` at each start, which `ReevaluationReported` reports | `backfill` |
| `tracked` | a download with a row in `downloads`, whatever its state: `TrackedDownload` | `downloaded`, `active` |
| `response model` | what a use case returns, named from its verb: `FileListing`, `NodeDescription` | `result`, `view` |
| `view model` | a `<Thing>ViewModel`, what a webui template renders, its values already text | `view` |
| `wake` | `Waker` wakes the job waiting on a `WakeSubject` | `signal`, `nudge`, a string subject |
| `fake` | a double that behaves as its port promises: a store reads back what it was written, a clock moves | a stub or a spy, which keep the `Fake` prefix for now |
| `stub` | a double whose reads return what its test gave it, whatever was written: `FakeSourceObservationStore` | a fake |
| `spy` | a double that keeps the calls it receives for its test to read: `FakeNotifier` | a fake |
| `contract` | a port's promise as a test suite: `<Port>Contract`, run by a `Test<Implementation>` subclass per implementation | an adapter's error mapping |
| `store` | one object implementing a `<Thing>Writer` and its `<Thing>Reader` over one state, the reader reading what the writer wrote: a fake's is `Fake<Thing>Store` | a fake for each port of the pair |
| `record`, `set` | a `Writer`'s two verbs: `record_` adds a fact and leaves the earlier ones (an observation, a decision, the node id written once), `set_` replaces a current value | `write_`, `save_`, `mark_`, `publish` |
| `status reading` | `StatusReading`, a client's status at one read, its `status` `None` when its API did not answer; a `PublishedReading` is one `InMemoryStatusReadingStore` holds, with its `published_at` on the monotonic clock | a source's reading |
| `audience` | who a notification is for: `community`, `operations` | `tag`, `channel` |
| `notification` | `Notification`, what a `Notifier` sends each destination of an audience, carrying its node: to the operations, a `RelayedLogLine`, an event's log line and the `detail` it may have; to the community, a typed kind the notifier writes out (`TierRise`, `SourceAlert`, `CompletedDownload`) | a log line, which an operations notification only relays |
| `node metric` | a measurement of the node's own running, such as the searches done or the free disk, which Prometheus reads: a `NodeCounter` or a `NodeGauge` names one, with its description and its label class; `NodeMetricSample` is one series and its value | a bare `metric`; a file's or a source's figures |
| `health state` | `HealthState`, a dependency's state of health, as one rule sees it: healthy at first, then failing or healthy again | `status`, a client's |
| `health rule` | `HealthRule`, judges a dependency's health from its latest checks, such as "aMule does not answer": failing once it detected its case `in_a_row` checks in a row, healthy again once it did not as many in a row | a health `condition` |
| `detected` | what a rule saw or not at one check, the boolean `NodeHealth.record` takes; a rule counts them in a row | `failure`, `success`, `outcome`, `problem` |
| `external dependency` | `ExternalDependency`, something the node depends on and does not control, its health judged by its rules: the aMule client, one of its channels, its download disk, a notification destination | `component`, `unit`, `service`; a package's or a module's dependency (tach, deptry) |
| `outage` | something failing outside the program, such as aMule not answering or Kad off its network: a rule of an external dependency failing tells it | a bug, which is our code's |
| `health alert` | `HealthAlert`, an alert and its end, two events named after their subject and rule (`ClientUnreachableAlert`) or after their rule alone (`DiskSpaceLowAlert`, `SendsFailedAlert`), the end's with `Ended`, opened and ended through the node's health; its own key, a value built from its events' fields, which carry only what names its subject and the run's constants | a notification, which an alert's event becomes |
| `expected error` | `ExpectedError`, an error the code expects from outside, the base of every error a driven port declares: aMule down (`ClientError`), a store refusing a write (`StoreError`) | a `declared failure` |
| `bug` | an exception nobody expected: anything an iteration raises but an `ExpectedError` | an `unexpected error`, a `failure` |
| `notification destination` | `NotificationDestination`, where the notifier sends a notification, one per configured URL, named by its URL's scheme and its audience (`discord community`), never by its URL, which carries a webhook's token | an `ExternalDependency`, which is its dependency; a bare `destination` outside the notification code (the notifier, its outbox, sender and dispatcher), since a merge's destination is a catalog |
| `schema` | a pydantic model of a config file as written, in the config adapter only: `CrawlerConfigSchema` | the domain object it builds |
| `wall clock` | `WallClock`, the UTC time of day: every stamp a row, an event or a view model carries | an interval or a deadline kept in memory |
| `monotonic clock` | `MonotonicClock`, its `MonotonicInstant`s: every interval and deadline kept in memory; `p2pwatch_amule`'s only sleeps | a stamp, anything persisted |
| `persisted wait` | a wait that survives a restart: its start on the wall clock and its duration, clamped by `remaining_wait` when the node meets it again | a deadline persisted alone |
| `own tests` | a module's own tests: the test files named after it, in the directory mirroring its own (`tests/a/test_b*.py` for `src/<pkg>/a/b.py`) | a test that runs the module in passing |
| `claim` | one of our OpenVEX `not_affected` statements: an advisory id and its justification; `read_claims` returns a VEX file's justifications by advisory id; a `ClaimProblem` is what a check finds wrong with an advisory's claims, its message worded once | `statement` past `OpenVexReader`; `violation` for a `ClaimProblem`, which may contradict no premise |
| `premise` | the falsifiable fact a claim rests on: an image premise holds of an image's SBOM, its descriptor in `PREMISES`; a code premise holds of our code, a code rule checks it | the claim itself |
| `code rule` | the ast-grep rule that checks one code premise, in `packages/vex_checks/ast-grep/rules/`, its id the advisory id of the claim it backs; `poe vex-code-claims` scans them | a gate rule of `ast-grep/rules/`, which checks a code pattern |
| `circle` | one of a hexagon's four concentric parts, read from the path: `domain`, `application`, `adapters`, `composition`; `application`'s `ports`, `services`, `steps` and lifecycle are tach's layers inside it | `layer`, tach's word |
| `hexagon` | one application, its core and its adapters, which never imports another hexagon; `p2pwatch` is one | a package |
| `driving` | the side that calls the core: a driving port is a use case, which a driving adapter calls (the command line, the webui) | `primary`, `inbound` |
| `driven` | the side the core calls: a driven port is what the core needs, a driven adapter implements it (SQLite, amuleapi) | `secondary`, `outbound` |
| `use case` | an operation the core offers to be called from outside, its driving port, an abstract class in `application/ports/driving/`: `ValidateConfigUseCase` | `interactor` |
| `service` | a use case's implementation, a class in `application/services/`: `ValidateConfigService` | a step; a notification destination |
| `step` | a piece of the program the composition builds, behind no driving port: a class in `application/steps/`, one per module, `NodeIdResolver` | a service |
| `job`, `iteration` | `Job`, a task the node repeats: a wait, then an iteration, again, such as `StatusWatcher` reading aMule's status; each job computes its wait from its own state, the first iteration's included | a `loop`; an asyncio `Task`; a CI job; for an iteration, the event loop's turn |
| `stall` | a watched activity without progress for `health.no_progress_alert_after_seconds`, whose alert its client's `StallWatch` opens through the node's health | a download making no progress |
| `time limit` | the longest a job's iteration may last, the bounds on its path plus a margin (`AmuleJobTimeLimits` for the jobs over the client); a `SupervisedJob` is a job and its limit, an iteration past it cut as a bug (`IterationTimeoutError`) | a `timeout`, a request's; a `deadline`, the shutdown's |
| `last-resort exit` | the process's exit with every thread's stack, exit 1, a margin past the shutdown's deadline, whatever holds it, which `FaulthandlerExitTimer.exit_after` sets on `faulthandler`'s one timer as soon as the stop is decided, and only the process's end cancels | the shutdown's `deadline`, which cuts only what awaits; Docker's kill |
| `lifecycle` | the program from its start to its stop, which the composition runs: `CrawlerLifecycle`, `PortSyncLifecycle`, behind no driving port | `app` |
| `composer` | `ProcessComposer`, `CrawlComposer`, `ReadingComposer`: a composition's object building the node's objects of one lifetime, the process's, the crawl's or a reading thread's of the webui, each once, at its first read, from the longer-lived ones it receives; the process's makes every adapter a test replaces | `wiring`, `container`, `locator` |
| `micros` | an integer of microseconds: an instant counts from the epoch; a column holding one is named `<x>_micros` too | a bare `_at` on an `int`, a column's included |
