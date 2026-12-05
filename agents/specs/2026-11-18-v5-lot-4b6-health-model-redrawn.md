# v5 lot 4b6: the health model redrawn

Tier Spec. This spec redraws part of the model of `agents/specs/2026-11-15-v5-lot-4b-health-model.md` (the lot 4b
spec): its D1, D4, D6 and D14 to D16 are replaced by the decisions below, and its D18 gains the word "outage"; its
other decisions stand. Lot 4c is rewritten on this spec's names once this lot has merged.

Why: reading lot 4b5's stack (#791, #798, 2026-11-18), the operator found the objects around the restarts and the
alerts hard to follow, and the model mixed two causes: a bug of our code, and an outage of something outside the
program. Every decision below was settled with the operator in that review, on 2026-11-18. The stack's last three
pull requests, #798, #799 and #801, which began them, were closed unmerged; #801 is read as a draft of blocks 30
and 35.

## 1. In short

A bug is our code's: the supervisor counts the bugs of each object it can rebuild (the aMule client, the webui, the
notifier) and rebuilds the object whose bugs keep coming back, waiting longer each time. When three rebuilds repair
nothing, the cause lies in something shared, so the crawler stops and Docker starts it again, whole; this goes on
without end, slowly, an alert at each round. (Corrected: each work is judged on its own turns; a work three rebuilds
do not repair leaves its object unrepaired, with an alert; the crawler restarts only when one of its functions is
wholly lost: the webui, the notifications, the crawl (every search failing), or the downloads. D32 to D34.)

An outage is outside the program: amuled silent, Kad off its network, the disk full, Discord refusing, a refused
password. What can have one is an external dependency, and each of its rules carries the alert it sends, or none. The
node's health tracks the outages alone.

Every notification goes through one outbox: a turn leaves its notification there and ends, a work of the notifier
sends it. The outbox lives in memory and is saved in `local.db` at each change, so a notification survives a restart
of the node; a save that fails is an outage of the local database, with its alert.

## 2. What the operator will see

- **A bug rebuilds, an outage alerts**: no log line says a channel has bugs any more; a bug names the object it
  rebuilds. (Corrected: a bug the rebuilds do not repair alerts too, D33.)
- **An object whose bugs repeat is rebuilt after 1, then 2, then 4 minutes**; the third rebuild in vain sends an alert
  and the crawler restarts, amuled untouched. A node that keeps failing so restarts every 7 minutes and its start at
  least. (Corrected: a work three rebuilds do not repair leaves its object unrepaired, with an alert; the crawler
  restarts when the webui, the notifications or the crawl is wholly lost. D32 to D34.)
- **A refused password calls the operator**: an alert at the start, at a rebuild or while the node runs, the node
  running and logging in again every 30 minutes at most. It no longer stops the node at its start.
- **A notification already decided survives a restart of the node**; one may be sent twice when the node stops in the
  middle of its send.
- **A local database that cannot be written alerts**: the notifications still go out, and the alert says they would be
  lost at the next restart.
- **Today's alerts are unchanged**: their text, their start and their end.

## 3. Decisions

### Two causes

- **D20. A bug is a fault of our code; an outage is something failing outside the program. A bug is the
  supervisor's, which rebuilds; an outage is the node's health's, which alerts the operator.** *Two causes call two
  answers. Recorded together, a bug in a Kad search read as `channel amuled kad, bugs: healthy to failing`, as if Kad
  had the bug.* (Corrected 2026-12-04: the supervisor rebuilds nothing; a work whose bugs keep coming opens its own
  alert, lot 4d's D48.)
- **D21. A known error is repaired where it is seen when that code can repair it; it is an outage when nothing in the
  program can; it is left to rise as a bug when only a rebuild repairs it.** The expired session is the first case
  (the client logs in again on a 401), aMule off the second, a state in memory gone wrong the third. *An error is
  handled at the lowest level that knows how, and nowhere else (Armstrong): the supervisor tells only an expected
  error from a bug, coupled to no part of the program.* (Corrected 2026-12-04: no rebuild repairs the third case; it
  rises as a bug, which its work's alert tells, lot 4d's D48.)

### Outages

- **D22. What can have an outage is an external dependency: amuled, each of its channels, the download disk, the
  local database and each notification service. Each of its rules carries the alert it sends, or none.** Download
  tracking is no longer one: "disk space low" goes to the download disk, "connected to no network" to amuled. The
  webui has none: its thread ending is a bug. *A "component" reads as an object of the program, as in Spring, where
  these are things the node depends on without controlling them (the SRE book's dependencies). Built together, an
  alert without a rule cannot exist, and a rule without an alert says so.* (Corrected 2026-12-04: every rule carries an
  alert and its end, lot 4c's D36; the local database is no longer one, lot 4d's D55.)
- **D23. The node's health tracks the outages alone: it logs each change and dispatches its alert, as every other
  event is dispatched.** *The alerts are its only reader once the bugs are the supervisor's; with the sends recorded
  by the notifier's work, the dispatcher no longer needs the node's health, and the cycle that needed a subscriber
  plugged in later ends.* (Corrected 2026-12-04: every alert opens and ends through it, an outage's or not, and it
  keeps the open ones, lot 4c's D35; a work's bugs alert among them, lot 4d's D48.)
- **D24. A refused password is an outage of amuled, with its alert: at the node's start, at a rebuild of the client,
  or at a turn. The node never stops nor restarts for it; the client logs in again after 1 minute, then twice as long
  each time, 30 minutes at most.** *A restart repairs no configuration: the operator must be called, and a node
  stopping at its start on it would loop under Docker. One login a minute at most stays under amuleapi's lockout (5
  refused logins in 60 s); 30 minutes bounds how long a corrected password waits.* It was lot 4c's. (Corrected
  2026-12-04: the client is never rebuilt, lot 4d's D48.)

### Bugs and rebuilds

- **D25. The supervisor counts the bugs of each object it can rebuild, over every turn of the object's works: failing
  at 3 in a row, healthy again under 2 in the last 10. A rebuild forgets them.** *The object is what a rebuild renews.
  A bug that comes back on one keyword alone, between healthy turns of the others, rebuilds nothing, which is right: a
  bug that repeats identically is in the code, and no rebuild fixes it; each one keeps its line and its trace.* (Corrected: replaced by D32 and D33, the merged count letting a fast healthy work
  hide a slow one's bugs, the holistic review on 2026-11-21.)
- **D26. The supervisor alone decides each rebuild and runs it: it stops the object's works, closes the object, has
  its builder build a new one and runs that one's works, after 1, then 2, then 4 minutes. A rebuild is in vain when
  the object's bugs turn failing again before they are healthy, or when it raises; the count resets once they are
  healthy.** (Corrected: when a rebuild is in vain and when the count resets are D32's.) *An OTP supervisor holds both the strategy and its bound; the restart policy, its request, its runner and
  the subscriber plugged in later only joined two halves, which the node's health separated. The waits double, as
  every backoff the literature names does, and stop at the third, which D27 hands over.* (Corrected 2026-12-04: no
  object is rebuilt, lot 4d's D48.)
- **D27. At the third rebuild in vain, an alert is dispatched, and the crawler stops with an error, which says why
  it stopped; Docker starts it again, whole; without end.** *A cause in something shared (the database connections,
  the matching engine) is renewed only with the whole process. The literature never gives up and never loops fast: it
  waits longer, then calls a human (Kubernetes' `CrashLoopBackOff`, the SRE book). D26's waits hold the pace in
  memory, so nothing persisted holds it, since a broken database would break it too. Docker's `on-failure:3` never
  resets its count and restarts nothing after a reboot (appendix C).* (Corrected: the supervisor stops its works and
  ends its supervision with the error, as an OTP supervisor past its bound stops its children then itself; the
  lifecycle dispatches the alert, empties the outbox and exits with the error, the operator on 2026-11-20.)
  (Corrected: its trigger is D34's, no longer an object's third rebuild in vain.) (Corrected 2026-12-04: the crawler
  never restarts itself, lot 4d's D48.)
- **D32. The supervisor judges each work on its own turns: failing at 3 bugs in a row, healthy again once fewer than
  2 of its last 10 met one, unknown before its third turn; a rebuild keeps them, so a failing work stays failing until
  it heals. A work turning failing has its object rebuilt, with every work over it, after 1, then 2, then 4 minutes. A
  rebuild is in vain when a work of the object meets 3 bugs in a row after it, or when it raises; the count resets
  once every work of the object that turned failing is healthy again.** *Each child judged alone, the shared state
  restarted with all its dependants, is OTP's `one_for_all`; a work that never ran, such as a service seldom notified,
  never failed, so it holds no reset back.* (Corrected 2026-12-04: a work turns healthy again after 3 turns in a row
  without a bug and starts healthy, lot 4d's D50; one turning failing opens its own alert and rebuilds nothing, D48.)
- **D33. After three rebuilds in vain, the object is left unrepaired: it is not rebuilt again until its count resets,
  its works run on, the failing ones failing alone, and one alert names the object, its failing works and their two
  possible causes, a bug of their own or a shared state a restart of the crawler would renew; its end goes when the
  count resets. A work turning failing while its object is unrepaired rebuilds nothing.** *Nothing tells a work's own
  bug from a wider shared state but a restart, so the ambiguous case calls a human (the SRE book) rather than
  restarting every network for one keyword.* "Unrepaired", since "degraded" already names an outage. (Corrected
  2026-12-04: no object is rebuilt nor left unrepaired, lot 4d's D48.)
- **D34. Each work serves one of the crawler's functions: the webui, the notifications, the crawl, whose works are
  every P2P client's searches, and on a node that downloads the downloads, whose works are every client's download
  and source tracking; the status reading serves none. The crawler restarts when a function is wholly lost: every object serving it
  unrepaired and every one of its works failing, a work that never turned not failing; an object whose third
  rebuild raised holds no work and counts as failing.** (Corrected: worded as its rows read, a service never sent to
  keeping the notifications, the lead on 2026-11-21.) *The restart is the one answer automated without
  doubt: a function the node exists for is gone, and no smaller rebuild brought it back. A client whose searches all
  fail is lost to the crawl though its status reading answers; one client lost among others leaves the others
  crawling, which holds with the networks to come. A node that finds its episodes and never downloads them has lost
  what it exists for.* The operator, 2026-11-21. (Corrected 2026-12-04: the crawler never restarts itself, and a work
  serves no function, lot 4d's D48.)

### Notifications

- **D28. Every notification goes through one outbox, in memory: a turn leaves it there, without awaiting anything,
  and ends; a work of the notifier sends it, one entry per notification and service, removed once its send has ended:
  sent, refused, past its timeout or met a bug; a send cancelled, by a rebuild or the shutdown, keeps its entry.** *One way, safe by its design: nothing awaited between a decision and its entry, no
  cut turn and no rebuild loses it, so the shielded sends, the dispatcher's check of a notifier rebuilt meanwhile and
  the notification timeout in the turns' time limits all go. An entry kept after a bug would rebuild the notifier, then
  restart the node, without end.* (Corrected 2026-12-04: no rebuild cancels a send, lot 4d's D48.)
- **D29. The outbox is saved in `local.db` at each change and read back at the start; a save that fails is an outage
  of the local database, which the notifier's work records at each turn, its alert going out from memory. At the shutdown, the outbox is emptied within the shutdown
  bound.** *Sending from memory keeps one way to send whatever the database; saving lets a notification survive a
  restart, sent at least once, twice when the node stops in the middle of its send. Emptied at the shutdown, D27's
  alert goes out even when `local.db` cannot be written. The outbox keeps the end of its latest save and records
  nothing itself, so it needs no node's health and leaves no cycle.* (Corrected 2026-12-04: the outbox lives in memory
  only, a notification caught by a stop lost, lot 4d's D55.)
- **D30. A refused send is tried once, as today.** *Retried, a removed webhook would be retried without end, and would
  need a rule to give up.*

### How the lot is cut

- **D31. Lot 4b6 is one stack of its own, with its closing block, its holistic review, its handoff and a reading
  guide at the head of its first pull request.** *The operator reads and merges it whole before lot 4c is rewritten on
  its names.*

## 4. Acceptance

Commands and the output that fails each row: appendix B.

### Bugs and rebuilds

| Check | After the lot | On `main` |
|---|---|---|
| A bug at every turn of the client's works | the client rebuilt after 1, 2, then 4 min, then an alert and the crawler exiting with an error | rebuilt three times in vain, then never again |
| A bug at every turn of one keyword's search, the others healthy | nothing rebuilt, each bug logged with its trace (Corrected: the client rebuilt after 1, 2, then 4 min, then unrepaired, its alert naming the search; the crawler not restarted) | the client rebuilt three times, that search's bugs rule failing |
| Both eD2k searches cut at their time limit at every turn, the status reading healthy | (Corrected, added: the client rebuilt within the third cut) | the client rebuilt, the channel's bugs rule failing |
| Every search failing after the client's rebuilds, the status reading healthy | (Corrected, added: the client unrepaired, the crawl lost, the crawler restarting with its alert) | the client rebuilt three times in vain, then never again |
| Download tracking and source tracking failing after the client's rebuilds, the searches healthy | (Corrected, added: the client unrepaired, the downloads lost, the crawler restarting with its alert) | the client rebuilt three times in vain, then never again |
| One of two notification services failing at every send, the other never sent to | (Corrected, added: the notifier unrepaired, the notifications not lost, the crawler running) | n/a |
| After three rebuilds in vain, the failing work healthy again | (Corrected, added: the unrepaired alert's end sent, the next bugs rebuilding after 1 min) | n/a |
| After two rebuilds in vain, ten healthy turns, then bugs again | rebuilt after 1 min, the count back at zero (Corrected: back at zero only under 2 bugs in each work's last 10 turns; three turns not all bugs reset nothing) | the count reset by the parts' bugs rules |
| The webui's thread dying | the webui rebuilt and serving again | the same |
| A bug at every send of the notifier | the notifier rebuilt after 1, 2, then 4 min, then the crawler restarting | the notifier rebuilt three times in vain, then never again |
| A bug in a Kad search | no `channel amuled kad, bugs` line | `channel amuled kad, bugs: unknown to failing` |

### Outages

| Check | After the lot | On `main` |
|---|---|---|
| A refused password at the start | the node running, the password alert sent, one login a minute at most | the crawler stops, at every start |
| A refused password while running | the password alert, the node running | an expected error each turn, no alert |
| The password right again | the password alert's end | n/a |
| aMule connected to no network | amuled's "connected to no network" rule failing, in the log | download tracking's rule failing |
| One notification service refusing every send | its "sends failed" rule failing, in the log, no alert | the same |

### Notifications

| Check | After the lot | On `main` |
|---|---|---|
| A notification decided, the crawler stopped before its send | sent after the restart | lost |
| A decision's write and its notification | no suspension between the two | an awaited, shielded send |
| `local.db` refusing every write | every notification sent, the local database's alert | every notification sent, no alert |
| The third rebuild in vain, `local.db` refusing every write | its alert sent before the crawler exits | n/a |
| Two services, one refusing | the other sent once, the refused one not tried again | the same |

### What must not change

| Check | Observed by |
|---|---|
| The lot 4b spec's "What must not change" table | each of its rows, as that spec observes it |
| Today's alerts | a test written in block 5, against `main`: each alert's planned log line, severity and notification, and the reading it starts and ends at, the same at the lot's end |
| aMule unreachable | nothing rebuilt, the unreachable alert |

## 5. Blocks

One stack from `main`, its blocks numbered by fives; each block's size is estimated against its parent (appendix C).

| Block | Branch | Content | Estimated size |
|---|---|---|---|
| 5 | `test/todays-alerts-held` | today's alerts held by a test | 221 lines, 3 files (Corrected: cut out of block 10, which came to 663 lines, the lead on 2026-11-18) |
| 10 | `refactor/external-dependencies` | the component renamed an external dependency | ~250 lines, ~30 files, past the file bound (Corrected: 448 lines, 51 files, its parameters, attributes and locals uncounted by the estimate) |
| 13 | `test/steps-read-handed-on-notifications` | the steps' tests read the notifications their dispatcher hands on | 46 lines, 10 files (Corrected: cut out of block 15, the lead on 2026-11-18) |
| 15 | `refactor/notifications-through-the-outbox` | the outbox in memory, the notifier's work sending from it | ~700 lines, ~13 files, past the line bound (Corrected: 1 542 lines, 31 files, the dispatcher's send tests moving to the notifier's work and every test building a dispatcher uncounted by the estimate, accepted by the operator on 2026-11-18) |
| 20 | `refactor/shielded-sends-removed` | the shielded sends and the notification timeout in the turns' limits removed | ~350 lines, ~14 files (Corrected: 213 lines, 18 files, the shielded sends alone) |
| 23 | `refactor/no-notification-timeout-in-time-limits` | the notification timeout in the turns' limits removed | 37 lines, 7 files (Corrected: cut out of block 20, which came to 25 files, the lead on 2026-11-18) |
| 25 | `feat/outbox-saved` | the outbox saved in `local.db`, the local database an outage | ~650 lines, ~14 files, past the line bound (Corrected: 913 lines, 22 files, the outbox saved and read back alone, past both bounds, accepted by the operator on 2026-11-19) |
| 27 | `feat/local-database-outage` | the local database an outage, with its alert | 249 lines, 18 files (Corrected: cut out of block 25, which came to 1 161 lines and 31 files) |
| 28 | `refactor/channels-known-before-the-client` | the client's channels and request bound known before any client is built | 15 lines, 3 files (Corrected: cut out of block 30, the lead on 2026-11-20) |
| 30 | `refactor/client-built-whole` | the aMule client built whole at each rebuild, the supervisor keeping one record per object | ~600 lines, ~14 files, past the line bound (Corrected: block 35 merged in, the port shared by the three objects, the policy, the supervisor and the fake; 1 034 lines, 29 files, past both bounds, accepted by the operator on 2026-11-20) |
| 35 | `refactor/webui-and-notifier-built-whole` | the webui and the notifier built the same way | ~300 lines, ~6 files (Corrected: merged into block 30) |
| 37 | `refactor/supervisor-runs-its-objects-works` | the supervisor running the works of the objects it built | 201 lines, 12 files (Corrected: cut out of block 40, the lead on 2026-11-20) |
| 40 | `refactor/supervisor-counts-the-bugs` | the bugs counted per object and each rebuild decided by the supervisor; the restart policy and the bugs rule removed | ~1 200 lines (~700 removed), ~30 files, past both bounds (Corrected: 1 846 lines, about 1 100 removed, 40 files, accepted by the operator on 2026-11-20) |
| 45 | `feat/rebuild-waits` | the rebuilds after 1, 2, then 4 min | ~280 lines, ~4 files (Corrected: 76 lines, 7 files) |
| 50 | `feat/crawler-restart-past-three` | the crawler stopped with an error at the third rebuild in vain, its alert | ~300 lines, ~16 files (Corrected: 263 lines, 17 files) |
| 53 | `refactor/download-tracking-split` | download tracking split | 161 lines, 17 files (Corrected: cut out of block 55, the lead on 2026-11-21) |
| 55 | `refactor/rules-carry-their-alerts` | each rule carrying its alert, download tracking split | ~350 lines, ~12 files (Corrected: 1 012 lines, 683 removed, 30 files, past both bounds, the health alerter's cases moving to each domain module's tests and `node_id` given at 16 test sites, accepted by the operator on 2026-11-21) |
| 60 | `feat/password-refused-outage` | the refused password an outage of amuled, with its alert | ~280 lines, ~6 files (Corrected: 143 lines, 9 files) |
| 65 | `feat/login-tried-again` | the login tried again after waits that double | ~300 lines, ~6 files (Corrected: 247 lines, 9 files) |
| 70 | `feat/works-judged-alone` | each work judged on its own turns, kept across a rebuild, the count's reset (Corrected: added for D32, 2026-11-21) | 190 lines, 6 files |
| 72 | `feat/function-lost-restarts-the-crawler` | an object left unrepaired, each work's function, the crawler restarted when a function is lost (Corrected: added for D33 and D34, cut out of block 70, which came to 686 lines and 29 files) | 334 lines, 28 files, past the file bound, 15 of them the new required function at every site (Corrected: 364 lines with its fix-back, accepted by the operator on 2026-11-21) |
| 74 | `feat/unrepaired-object-alert` | the alert of an object left unrepaired, and its end (Corrected: cut out of block 70) | 205 lines, 13 files |
| 75 | `fix/one-sending-per-service` | one notifier's work per service, so that a service that never answers holds no other (Corrected: added, the holistic review's finding on block 15's one work) | estimated at its start (Corrected: 443 lines, 12 files) |
| 80 | `fix/lot-4b6-review-fixes` | the holistic review's fixes | (Corrected: the behaviour fixes, 283 lines, 15 files) |
| 82 | `refactor/lot-4b6-review-words` | the holistic review's fixes of names, words and unread surface | (Corrected: cut out of block 80, which came to 26 files; 204 lines, 17 files) |
| 90 | `docs/lot-4b6-wrap` | closing block | (Corrected: 4 lines, 1 file, `BACKLOG.md`; the handoff and this spec outside the count) |

A block past a bound carries one piece with its first reader: 10 a rename; 15 the outbox with its writer, the dispatcher, and its reader, the notifier's work; 25 the store with its
reader, the outbox at the start; 30 the port, its contract and its fakes with the first object built through them; 40
is mostly removals, the restart policy and its tests, which nothing reads once the supervisor counts.

The order: the rename comes first, so every later block is written in the lot's words (the operator, 2026-11-18); the
price is that the four components holding the bugs rule alone (the webui, the status reading, each keyword search,
source tracking) are named external dependencies until block 40 removes them. The outbox comes next (blocks 15 to
25): with every notification sent by the notifier's work, nothing outside the supervisor reads the latest notifier, so
the objects built whole (blocks 30 and 35) need no handle on it, and when the supervisor counts the bugs (block 40), a
send is already a turn of that work.

## 6. Limits and scope

### Accepted limits

- **An unrepaired object waits for the operator** (Corrected, added: D33): a work three rebuilds did not repair runs
  on failing, an alert naming it, until it is healthy again or the operator restarts the crawler.
- **A notifier unrepaired on its operations service alerts no one** (Corrected, added): its alert goes through that
  failing service; the community service, healthy or idle, keeps the notifications from being lost, so the crawler
  runs on; the log keeps the alert.
- **A node whose cause survives its own restart restarts every 7 minutes and its start, without end**, an alert at
  each round, until the operator steps in (the operator, 2026-11-18). (Corrected: 7 minutes of waits, plus the
  twelve bugs that turn the works failing four times, 60 s apart at least: 904 s for a search meeting a bug at every
  turn, `test_bugs_failing_rebuild_their_object_after_1_then_2_then_4_min_then_end_the_supervision`.)
- **An entry the start cannot read back is dropped**, in one warning line (Corrected, added: block 80, the holistic
  review): a notification an earlier version saved without a field added since is lost, where it stopped every
  start until the row was deleted by hand.
- **A burst of n notifications writes about n²/2 rows** (Corrected, added: block 80, the holistic review): the outbox
  saves its whole table at each change, a re-evaluation's tier rises included.
- **A notification can be sent twice** when the node stops between its send and the save of its removal.
- **A notification is lost when the process is killed** between a decision's write in `catalog.db` and the save of
  its entry, or before its save when `local.db` cannot be written.
- **A notification refused by its service, or whose send met a bug, is lost**, as a refused one is today.
- **A kept entry goes to the service that bears its name at the start**: two URLs of one scheme and audience swapped
  in the configuration between two runs swap their entries, both of the same audience.
- **When the notifier's bug survives the restart, its alerts never go out**: nothing else sends them; the log keeps
  them.
- **A rule that no code records stays unknown, and nothing says so**: each rule is recorded at one place, which that
  work's tests prove. A log line for a rule still unknown after a while was weighed and dropped: a community service
  a lost-media node seldom notifies stays unknown for days, healthy.

### Adjacent backlog items

- **Lot 4c**: its draft's D17 ("the crawler stops only when it cannot build its graph or the supervisor itself
  fails") is superseded by D27; its entry's "graph of parts" becomes the graph of dependencies.
- **Lot 4c** (Corrected, added): what the Node page and `/health` show of an unrepaired object, and D34's three
  functions as the real stops.
- **Multi network, stage 5**: a free-space check per client's output directory meets the download disk as one
  dependency.

## Appendix A. Design

Every piece sits in its ring: the outbox and the supervisor's records are steps of `application/`, with no I/O; the
outbox's saving is a driven port pair, `NotificationOutboxWriter` and `NotificationOutboxReader`, implemented by one
SQLite adapter; the dependencies, their rules and their alerts are `domain/`; the composition alone wires them.

### Names

| Name | What it is | Example |
|---|---|---|
| `ExternalDependency` | something the node depends on and does not control, which can have an outage; replaces `Component` | `client amuled`; `channel amuled kad`; `download disk`; `local database`; `notifier discord community` |
| `HealthAlert` | the alert a rule of a dependency sends when it turns failing, and its end when it turns healthy again, or none | Kad's "off its network for 5 min", then "back on its network" |
| `NotificationOutbox` | the notifications left to send, in memory, one entry per notification and service | |
| `NotificationOutboxWriter`, `NotificationOutboxReader` | the outbox's save in `local.db`: `set_pending_notifications(entries)` replaces it, `read_pending_notifications()` reads it back | |
| `SupervisedObject` | the supervisor's record of one object it rebuilds, private to it: its builder, the latest object built, whether each of its latest turns met a bug (judged by `BUGS`' thresholds), its rebuilds in vain (Corrected: the turns kept per work, D32; its function and whether it is unrepaired, D33, D34) (Corrected: `_SupervisedObject`, block 82) | the aMule client's record |
| `outage` | the glossary's word for something failing outside the program | aMule off, a refused password |

Removed: `Component`, `BUGS` as a rule of a dependency, `RestartPolicy`, `RestartRequest`, `RestartRunner`,
`node_restart_policy`, `HealthSubscriberBuiltLater`, `dispatch_shielded`, `finish_shielded_dispatches`,
`CurrentNotifier`'s check of a rebuilt notifier, `notification_timeout` in `AmuleWorkTimeLimits`, the components
that held `BUGS` alone (`status_reading_component`, `keyword_search_component`, `source_tracking_component`,
`webui_component`).

Each dependency keeps its name in the log (`client amuled`, `channel amuled kad`), but download tracking's, which
becomes `download disk`. Each block corrects the glossary lines and the paragraphs of
`docs/contributing/architecture.md` (§10.1, §10.2) and `domain/health/__init__.py` that it makes false.

### The model, as the code reads

```python
# domain: what can have an outage, each rule with its alert or none
kad = ExternalDependency(name="channel amuled kad", rules={
    CHANNEL_NOT_CONNECTED: HealthAlert(when_failing=ChannelDegraded(...), when_healthy_again=ChannelRecovered(...)),
    SEARCHES_FAILED: None,
})

# application: the status reading records an outage check
await node_health.record(on=kad, rule=CHANNEL_NOT_CONNECTED, detected=not status.kad.connected)
# node_health: logs the change, dispatches its alert; the dispatcher logs it and leaves it in the outbox

# application: the supervisor, once a turn has ended (Corrected: per work, D32)
over.record_turn(supervised, met_a_bug=met_a_bug)  # one work failing: rebuild after 1, 2, then 4 min
```

### Block 5, today's alerts held

- A test holding today's alerts against `main`: each alert's planned log line, severity and notification, the reading
  each starts and ends at; it stays unchanged to the lot's end.

### Block 10, external dependencies

- `Component` renamed `ExternalDependency` through Serena, the class and its `component` names; the glossary's
  `component` line becomes `external dependency`, `outage` added.

### Block 15, the outbox in memory

- `NotificationOutbox`, a step: `leave(notification, services)` adds one entry per service, synchronously, and wakes
  the notifier's work; `oldest()` and `remove(entry)`.
- The dispatcher plans, logs, writes the metrics, then leaves the notification, with no await before; its `_send`,
  `_send_to`, `CurrentNotifier`, its check of a notifier rebuilt meanwhile and its `notification_timeout_seconds` go.
- The notifier's work, handed back by the notifier's rebuild: each turn sends the oldest entry within
  `notification_timeout_seconds`, records "sends failed" on its service in the node's health, removes the entry once
  the send has ended (sent, refused, past its timeout, or met a bug, which is a bug of its turn, recorded on its
  service's bugs rule until block 40); a cancelled send keeps its entry. Its time limit: one send's timeout plus the
  margin. Its wait: until the outbox holds an entry.
- At the shutdown, the lifecycle sends what is left within the shutdown bound, then stops.
- The glossary gains `notification outbox` and the notifier's work.
- (Corrected: as built in block 15, 2026-11-18. The notifier's work is one work over every service, so a bug of a send
  is recorded on every service's bugs rule, the object's count of D25 a block early; its log line is the supervisor's
  `bug in notification sending`, refusals and timeouts keeping theirs. The shutdown's last sends go through a
  notifier the lifecycle builds at the start, nothing else holding the latest one from block 30. The outbox waits
  through the `Waker` port, `WakeSubject.NOTIFICATION`; an entry is a `PendingNotification`. With no service
  configured, the notifier hands back no work.)

### Blocks 20 and 23, the shielded sends removed

- 20: `dispatch_shielded` and its four callers (`download_tracker`, `file_judge`, `source_watcher`,
  `health_alerter`), `finish_shielded_dispatches` and its call in `crawler_lifecycle`. (Corrected: as built, the
  acceptance test covers the health alerter too, and its `call_soon` callback is scheduled before the step's call, so
  it proves no suspension from the turn's start to `leave`, which holds the spec's interval.)
- 23: `notification_timeout` in `AmuleWorkTimeLimits` and its two tests.

### Block 25, the outbox saved

- `NotificationOutboxWriter.set_pending_notifications(entries)` and `NotificationOutboxReader.read_pending_notifications()`;
  one adapter, `SqliteNotificationOutboxStore`, over a new `local.db` table, its migration and its line in
  `docs/migration-4x.md`; `NotificationOutboxStoreContract`, run by the SQLite store and the fake.
- The four kinds of notification kept in an entry: the relayed log line, the tier rise, the source alert, the completed
  download.
- The outbox saves itself at each change, keeps the end of its latest save, and reads itself back at the start; an
  entry whose service no longer exists in the configuration is dropped at the start, in one log line.
- 27 (Corrected: cut out of 25): the notifier's work records, at each turn, whether the outbox's latest save failed on
  the local database; the local database's dependency, rule and alert below. (Corrected: as built, the outbox reads
  itself back in its constructor, a failing read stopping the start as the backoff's does; each refused save logs one
  warning.) (Corrected: block 80, an entry it cannot read back, such as a row an earlier version left without a field
  added since, is dropped in one warning line; a read the database refuses still stops the start.)
- The local database: a dependency, its rule "saves failed" (failing at 3 in a row, healthy again under 2 in the last
  10, as "sends failed") with its alert, `operations` audience: "notifications not saved in local.db: lost at the next
  restart", its end "notifications saved again". The glossary gains `local database` and `saves failed`.

### Blocks 30 and 35, built whole

- Each restartable is built whole at each rebuild: `Restartable.works()` and `close()`, `RestartableBuilder.build()`
  (#801, read as a draft, without its handle on the latest object, which nothing reads once the outbox sends).
- `SupervisedObject`, private to the supervisor: one per builder, its latest object, closed at the shutdown.
- 30 brings the port, the builder, their contract and fakes, and the aMule client; 35 the webui and the notifier.
  (Corrected: 35 merged into 30, a block keeping the old shape beside the new one for the webui and the notifier.)
- The restart policy still decides until block 40. The glossary gains `restartable builder`.

### Block 40, the supervisor counts the bugs

- Each `SupervisedObject` keeps whether each of its object's latest turns met a bug, judged by `BUGS`' thresholds
  through `HealthRule.state_after`, forgotten at each rebuild, unknown until three turns, and its rebuilds in vain.
- The supervisor records each turn of the object's works there, never in `NodeHealth`; it rebuilds at once when they
  turn failing, three rebuilds in vain at most, then none until block 50, as on `main`.
- `RestartPolicy`, `RestartRequest`, `RestartRunner`, `node_restart_policy` and the restart policy's
  `HealthSubscriberBuiltLater` go; `BUGS` leaves every dependency's rules, and the four that held it alone go.
- A rebuild raising an `ExpectedError` counts in vain, logged in one warning line (the lot 4b spec's D15).
- (Corrected: as built in blocks 37 and 40. The supervisor runs the works of the objects it built, so no work escapes a
  rebuild and the policy's refusal at construction goes; `SupervisedWork` loses its dependencies, the supervisor its
  node's health; `BUGS` and the three-rebuild bound live in `supervisor.py`; the rebuild's line reads `restarting
  client amuled: bugs in its works`.)
- The glossary's `bugs rule`, `restart policy`, `rebuild in vain`, `restartable` and `supervisor` lines are corrected.

### Block 45, the rebuild waits

- The rebuild waits 1, then 2, then 4 minutes, in memory.
- (Corrected: as built in block 45, 76 lines, 7 files. The object's works stop as soon as its bugs turn failing; the
  wait comes before the close and the build, so nothing is counted while it waits and the outbox keeps its entries
  for the new notifier. A rebuild that raised counts in vain and doubles the wait too; the fixed 60 s between two
  rebuilds that raised goes.)

### Block 50, the crawler's restart

- At the third rebuild in vain: its alert dispatched, `operations` audience, "client amuled rebuilt 3 times in vain:
  the crawler restarts", then the shutdown requested with an error; the lifecycle empties the outbox, closes every
  object and exits non-zero. (Corrected: the supervisor stops the works and ends `supervise()` with the error; the
  lifecycle dispatches the alert, empties the outbox and raises it, the command line exiting 1. The run state and the
  supervisor's constructor stay as they are: the first draft's error in the run state took the block to 24 files.)
- `deploy/compose.yml` keeps `restart: unless-stopped`, which restarts the `p2pwatch` container whatever its exit
  code; `ed2k` is untouched.

### Block 55, each rule carrying its alert

- An external dependency's `rules`, a mapping from each rule to its `HealthAlert` or `None`, `HealthTransition`
  carrying the alert of its rule; `NodeHealth`, built with the dispatcher, dispatches it; the health alerter, its
  `_RULES_WITHOUT_AN_ALERT` and the alerts' `HealthSubscriberBuiltLater` go.
- Download tracking's dependency split: `DISK_SPACE_LOW` on the download disk, `CONNECTED_TO_NO_NETWORK` on amuled,
  recorded whether or not the node downloads.
- The glossary gains `health alert`; its `health alerter` line goes.
- (Corrected: as built, 53 splits download tracking alone. In 55, the test holding today's alerts changes only its
  setup, which built the health alerter the spec removes; its cases and assertions stay. The composition test that
  the status reading and the searches record on one channel dependency compares their names in the node's health's
  log, the subscriber that kept the transitions gone; the count of dependencies built still proves the sharing.)

### Blocks 70 and 75, the review's two MAJOR findings and the sending per service

- 70 (Corrected, added on 2026-11-21): each `SupervisedWork`'s latest turns judged by `BUGS`' thresholds, kept across
  a rebuild; a work turning failing rebuilds its object; `SupervisedObject` keeps the rebuilds in vain, reset when
  every work of it that turned failing is healthy again; at the third, the object unrepaired, the supervisor
  dispatching `WorksStillFailing` ("client amuled: search 'keroro' amuled ed2k still failing after 3 rebuilds: a bug
  of its own, or a shared state a crawler restart would renew", `operations`) and, at the reset, `WorksHealthyAgain`
  ("client amuled: every work healthy again"), the supervisor given the dispatcher for them. Each `SupervisedWork` names its function (`WEBUI`, `NOTIFICATIONS`, `CRAWL`, `DOWNLOADS`, or none for the
  status reading); a function wholly lost ends `supervise()` with `CrawlerRestartError` naming it, the lifecycle's alert
  "the crawl lost: every search failing after 3 rebuilds: the crawler restarts" (the webui's and the notifications'
  alike). The glossary gains `unrepaired` and `function`; `SupervisedObject`'s Names row and the model sketch read per
  work.
- (Corrected: as built in blocks 70 to 74. Each work's turns are kept under its log name, so a work built anew is the
  same work; while a rebuild is under way the old works' last turns decide nothing. `RebuiltInVain` becomes
  `CrawlerFunctionLost`, `CrawlerRestartError(function, rebuilds=)` reading "the crawl lost after 3 rebuilds", its
  alert "the crawl lost: every search failing after 3 rebuilds: the crawler restarts". Commit 2's function and
  restart came before the alerts, so that no block keeps the object unrepaired with nothing ending the supervision.)
- 75 (Corrected, added): the notifier's rebuild hands back one sending work per service, each over its own entries.
  (Corrected: as built, each work is `notification sending <service>` in the log, its bug line and the unrepaired
  alert naming the service; at the shutdown, `empty_the_outbox(senders)` sends every service's entries at once,
  again while a send left another, so the local database's alert is not left behind.)

### Blocks 60 and 65, the refused password

- 60: a rule on amuled, "password refused", failing at one detection, healthy again at one reading without it; the
  status reading alone records it, detected on `ClientAuthError`, not detected on any answered reading, nothing when
  amuled is unreachable. Its alert, `operations` audience: "amuled refuses the password: check the configuration", its
  end "amuled accepts the password again". The glossary gains `password refused`.
- 65: the client tolerates a refused password at its login as it tolerates an amuled not listening yet; after a
  refused login, every call raises `ClientAuthError` at once, without reaching amuleapi, until the next login, 1 minute
  later, then twice as long each time, 30 minutes at most.

## Appendix B. Acceptance, in detail

| Row | Test | Fails unless |
|---|---|---|
| A bug at every turn of the client's works | a supervisor test on virtual time, every work over a fake client raising | rebuilds start 1, 2, then 4 min after each in vain, and `supervise()` ends with the error after the third (Corrected: the alert is the lifecycle's test's, below) |
| One keyword's search | a supervisor test, one of three works raising at each turn | no rebuild in 30 turns, each bug logged with its trace (Corrected: three rebuilds after 1, 2, then 4 min, then the unrepaired alert naming that work, no `CrawlerRestartError`) |
| Both eD2k searches cut, status healthy | a supervisor test on virtual time: the status reading healthy every 60 s, a Kad search healthy every 5 min, both eD2k searches stuck past their 2 400 s time limit at every turn | a rebuild within the third cut |
| Every search failing, status healthy | a supervisor test, every search raising after each rebuild, the status reading healthy | `supervise()` ends with the error naming the crawl after the third rebuild in vain; with the status reading raising too and one search healthy, it never ends |
| One of two services failing | a supervisor test, one service's work raising at every turn, the other's never turning | the notifier unrepaired, `supervise()` never ending |
| The failing work healthy again | a supervisor test, after the unrepaired alert, ten healthy turns | the end dispatched, the count at zero |
| The count's reset | a supervisor test, turns `bug, bug, ok, bug, bug, bug` after a rebuild | the next rebuild waits 2 min, not 1 |
| Two in vain, ten healthy, then bugs | a supervisor test | the next rebuild comes 1 min after the bugs turn failing |
| The webui's thread dying | block 35's webui test, its thread stopped | a new thread serves |
| A bug at every send of the notifier | a supervisor test, a fake notifier raising | the notifier rebuilt after 1, 2, then 4 min, then `supervise()` ending with the error |
| A bug in a Kad search | a supervisor test reading the log | no line names `channel amuled kad` with `bugs` |
| A refused password at the start | a composition test, a fake amuleapi refusing the password | the node runs, the alert is dispatched, two logins never closer than 60 s; at the release candidate, on the node |
| A refused password while running | a status watcher test | the alert at the first refused reading |
| The password right again | a status watcher test | the end at the first answered reading |
| Connected to no network | a status watcher test, downloads off | amuled's rule failing |
| One service refusing | a notifier work test | its "sends failed" rule failing, no alert dispatched |
| A notification decided, then stopped | an outbox test over the SQLite store: leave, stop, read back | the entry sent after the start; at the release candidate, on the node |
| A decision's write and its notification | the real callers (`file_judge`, `download_tracker`, `source_watcher`) and the real dispatcher over a spy outbox whose `leave` asserts that a `loop.call_soon` callback, scheduled before the decision's write, has not run yet | the flag still unset when `leave` runs |
| `local.db` refusing every write | an outbox test over a store raising `StoreError` | every entry sent, the local database's alert dispatched |
| The third rebuild in vain, `local.db` refusing | a lifecycle test | the alert reaches the fake notifier before the exit, and the lifecycle raises the error |
| Two services, one refusing | a notifier work test | the refusing service's send tried once, the other sent once |

## Appendix C. Facts

| Probe | Result |
|---|---|
| `docker run -d --restart on-failure:2 alpine:3.20 sh -c 'sleep 11; exit 1'`, inspected after 90 s, Docker 29.9.2, 2026-11-18 | `restarts=2 status=exited exit=1`: the count never resets, each run past Docker's 10 s |
| Docker's documentation, restart policies | "The `on-failure` policy only prompts a restart if the container exits with a failure. It doesn't restart the container if the daemon restarts." |
| `deploy/compose.yml` | `restart: unless-stopped` |
| aMule 3.2.0's `docs/api/REFERENCE.md`, "Rate limiting" | the login limiter locks an IP out for 300 s after 5 refused logins in 60 s; a successful login does not clear it |
| The client's `open()` | tolerates an amuled not listening yet; raises on a refused password (Corrected: on `main`; block 65 has it tolerate a refused password too) |
| Block sizes, section 5 | estimated on `main` at `190cc145` from `git grep -w` counts of each name a block renames or removes and the lines of each module it rewrites, by an estimating agent; no `git diff` measured |

## Appendix D. For lot 7

What the operator pages must say, extending the lot 4b spec's appendix D:

- A refused password no longer stops the node, at its start included: an alert asks to check the configuration.
- A node whose rebuilds repair nothing restarts its crawler every 7 minutes and its start, an alert at each round.
  (Corrected: when a function is wholly lost, D34, each round 7 minutes of waits plus the bugs that turn the works
  failing; an object whose rebuilds repair only some of its works stays unrepaired, with its alert, D33.)
- A notification may be sent twice after a restart; one refused by its service is not sent again.
- The local database's alert: the notifications still go out, but would be lost at the next restart.
