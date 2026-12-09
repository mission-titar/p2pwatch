# The coined terms replaced by plain words

Tier Spec, settled with the operator in its Discuss on 2026-12-08 and 2026-12-09; the operator chose every decision
below. It ships the backlog's "An inventory of the coined terms" (Debt), entered by
`agents/specs/2026-12-07-composition-composers-and-connection-scopes.md` section 6. The inventory is
`.reviews/coined-terms-inventory.md` (gitignored), a named agent's, at `0732fde3`; the facts are measured there
(appendix C).

## 1. In short

The project gives words meanings of its own that a reader cannot guess: a "source point" is a stored reading of a
source, a "work" takes "turns", a "file judge" runs the matcher, a "token" is a named condition of the matching policy.
The glossary holds 110 rows, 34 of which only restate a class name, and the spec review asks a glossary row for every
new concept, which invites more. This lot replaces each coined term with a plain English word, the domain's or the
literature's, in the code and in the prose alike, keeps the few no plainer word says, cuts the glossary down to the
words a reader needs, and has the reviews refuse a new coined term.

## 2. What the operator will see

- `matcher.yml` says `conditions:` and `{ condition: <name> }` where it said `tokens:` and `{ token: <name> }`; the old
  keys are refused, the message naming the new one, and the matcher's refusals say condition, in their text and in
  the key path they print (`conditions.<name>`).
- The webui's file page says "Matched conditions", and the file, source and name pages' sources column "Server" where
  it said "Contact point".
- The catalog's column `source_variants.contact_point` is named `server`, which a query in the console reads.
- A few log lines and operations alerts change words: files "evaluated" for "judged", "decisions" for "verdicts", a
  job's "iterations" for a work's "turns", "jobs" for "loops"; `/health` and the Node page, which name an open alert
  by its message, follow.

## 3. Decisions

- **D1. Each coined term below gives way to a plain English word, the domain's or the literature's.** *A word with a
  meaning of the project's own is one more thing a reader must learn before following the code (the operator,
  2026-12-07).* Blocks 10, 20.

| Coined term | Becomes | Block |
|---|---|---|
| source point, latest point | source observation, the name of its table | 10 |
| contact point | server, eD2k's word for the server a source is logged on to | 20 |
| file judge, judge | file evaluator, evaluate, the matcher's own verb | 10 |
| source naming | source under name | 10 |
| token, token expression | condition, condition expression | 20 |
| part (an external dependency) | dependency | 10 |
| work, turn | job, iteration | 10 |
| watched function | watched activity | 10 |
| ring | circle, Martin's word in Clean Architecture | 10 |
| run state | shutdown request, its ports' own word | 10 |
| source rule, source premise, source claim (VEX) | code rule, code premise, code claim | 10 |
| display | view model, Martin's pair of the response model | 10 |
| verdict (a decision) | decision | 10 |

- **D2. A renamed term changes everywhere it is read: identifiers, modules, the living documents, the operator's site,
  and the operator-facing names it reaches; the dated records keep it.** *Prose that says a plain word where the code
  still says the coined one leaves the reader learning both (the operator: the vocabulary and the code are linked).*
  Blocks 10, 20.
- **D3. Five terms stay, since no plainer word says them: variant, Kad word, step, and the workflow's lot and block;
  `tier` and `detected` stay too.** *Each recurs, and the plain candidates collide or mean something else (a use case
  for step, a CI job or a pull request for block); the operator saw no need to change tier, and `detected` is plain
  English, a rule detecting its case (2026-12-09).* Block 30 gives variant and Kad word their glossary row.
- **D4. Every change the operator sees ships in one block, each with its step in v5's migration guide.** *v5 is the
  release that may break a surface, and the other renames then stay purely mechanical.* Block 20.
- **D5. A concept with two names keeps one.** *Two names make a reader look for two things: `part` and `dependency`,
  `verdict` and `decision`, a job called a `loop` in the log.* Blocks 10, 20.
- **D6. The workflow's defect classes are named after what happens to the defect, and a fix-back is said in plain
  words.** *A numbered class must be decoded each time it is read.* Block 30.
- **D7. The glossary holds a word only when it fixes one meaning among several, or is a coined term kept; a row that
  restates a class name goes.** *A class name already says what it is; the glossary is then the short list a reader
  needs.* Block 30.
- **D8. No coined term comes back: `.claude/CLAUDE.md`'s Naming forbids one, and both reviews check every new name
  against it.** *The reviews read every spec and every lot's diff; a gate's list of banned words would see only the
  terms already removed (the operator refused one).* Block 30.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks that hold them: appendix B.

### The operator

- **The operator's `matcher.yml` still says `tokens:`.** The crawler refuses it, naming `conditions` as the new key.
  *Today: it loads.*
- **The operator opens a file page.** It lists the matched conditions, and each source's server. *Today: "Matched
  tokens", "Contact point".*
- **The operator reads a source's server in the console.** The column is `source_variants.server`. *Today:
  `contact_point`.*
- **A job meets a bug at each of its latest iterations.** The operations alert says so, in those words. *Today: "a bug
  at each of its last N turns".*

### Reading the code

- **A reader meets one of D1's coined terms.** No identifier, living document or page of the site says it, the dated
  records and the migrations' history aside. *Today: each term's command of appendix B prints its lines.*
- **A reader opens the glossary.** Every row fixes one meaning among several or names a coined term kept. *Today: 110
  rows, 34 of which restate a class name.*
- **A reader of the workflow meets an adjacent defect.** It is fixed in place, asked or backlogged, by name. *Today:
  class 1, 2 or 3.*

### A new term

- **A spec introduces a name.** Its review checks the name against the rule that forbids coining one. *Today: the
  review asks a glossary row for every new concept.*
- **A lot's diff introduces a coined term.** The holistic review reports it as a finding. *Today: it reports a word the
  glossary maps elsewhere, never a coinage.*

### What must not change

- Every behaviour the tests check: each package collects as many tests as before, but the ones a block names, and each
  test file, under its new name, keeps its number of assertions. (Corrected: but `test_app.py`, to which block 40 adds
  three, the "Server" header of the file, source and name pages, the holistic review's F5.)
- The catalog's variants: a source variant recorded before the lot is found again by its content hash after it.
- Every metric, its labels and their values; every webui route; every `crawler.yml` key; the other config refusals,
  but a 4.1.0 `matcher.yml`'s, which names its `tokens` key alone until the key is renamed (section 6).

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/coined-terms-renamed` | every rename but server and condition, no text the operator reads; the spec; past both bounds | 2 130 lines, 285 files at most |
| 20 | `refactor/what-the-operator-sees` | server and condition, with the catalog's column and `matcher.yml`'s keys; the log's and the notifications' texts; past both bounds | 700 lines, 70 files at most |
| 30 | `docs/glossary-entry-rule` | the workflow's plain words, the glossary cut down, the Naming rule, the reviews, the backlog | 97 lines, 6 files |
| 40 | `docs/coined-terms-wrap` | closing block | 40 lines, 3 files |

One stack from `main`. The renames are mechanical, so they pass the bounds of `agents/workflow.md` in few blocks (the
operator, 2026-12-09), each of blocks 10 and 20 flagged for his approval: block 10 holds every rename that changes
nothing the operator reads, purely mechanical; block 20 every change he sees, the two renames of a surface with their
migration, refusals and tests, and the texts of the log and the notifications, apart so that its review sees them.
Block 30 comes once every rename is in, since its glossary is the one they leave. The estimates are a Sonnet agent's,
per term at `0732fde3`, summed per block, a file two terms share counted twice.

## 6. Limits and scope

### Accepted limits

- The dated records (`agents/specs`, `agents/plans`, `agents/handoffs`, `agents/reference`) and the migrations'
  scripts up to `0015` keep the old terms: they record what was, and a migration already applied is never edited.
- The download policy's answer stays a `DownloadVerdict`: it is no decision of the matcher's, so "verdict" keeps that
  one meaning (D5).
- No automated check sees a new coined term: the two reviews do (D8), as the operator chose over a gate's list.
- A merge refuses a source catalog of another schema version, as for every migration: a catalog at `0015` merges
  once a node of this lot has opened it.
- A 4.1.0 `matcher.yml` refused for its `tokens` key shows its other refusals under that key (`{segment}`, `min`) on a
  second run, once the key is renamed: the old key is not supported, and a second run is an acceptable price (the
  operator, 2026-12-09).
- Appendix B's commands read one line at a time: a two-word term split by a line break ("download" then "loop") escapes
  them. (Corrected: added by block 40, after the holistic review's F2 found four such lines at block 30's tip.)

### Decisions replaced

- Lot 4b's rename of the matcher's `Condition` to `TokenExpression` (`25f70c05`), made because the health model took
  "condition": lot 4d gave the health model rules, and the matcher takes the word back (D1).
- `.claude/rules/glossary.md`'s scope, "the words the code, the docs and the specs share": a word enters only as D7
  says.
- `agents/reviews/spec.md`'s "a new concept gets its glossary line in the same lot" (D8).
- `agents/workflow.md`'s Vocabulary, "two words, so neither is read for the other" (tier and defect class): the defect
  classes give way to what happens to the defect (D6).

### Adjacent backlog items

- **An inventory of the coined terms** (Debt): this lot ships it; block 30 deletes the entry.
- **New entry, Features**: a JSON Schema of `crawler.yml` and `matcher.yml`, generated from the config's schema and
  named by a `# yaml-language-server: $schema=...` comment, so that an editor checks a file's shape as it is written
  (the operator, 2026-12-09, after block 20's refusal that shows a 4.1.0 file's errors in two runs); written by block 30.
- **Lot 5, the webui**: it starts from the view models of block 10 and the sources' server of block 20.
- **Lot 7, the migration guide and the docs**: blocks 10 and 20 add their steps to `docs/migration-4x.md`, and every
  renaming block keeps the site true to its terms; lot 7 rewrites the site afterwards.
- **Multi network, stage 5**: a new network's source names its server, or none, as `SourceServer` allows per network.
- **A generic way to write the tests' stubs and spies**: the glossary's `fake` row still says the stubs and spies keep
  the `Fake` prefix; block 30 keeps that row, the entry staying open.
- **Lot 6**, **the Grype scan**, **sort the files view by first seen**, **the webui in the visitor's time zone**,
  **`merge` refuses a source whose schema is not the node's**, **mutation testing in the gate**, **contract tests for
  the fakes of outside systems**, **test quality**, **no wait left unarmed in a session**, **the tests stepping the
  virtual loop through a harness**, **adopt ty**, **a rule test naming no rule**, **drop the wxWidgets build**:
  untouched, none of them naming a term this lot renames but in its spec, a dated record.

## Appendix A. Design, block by block

### Every rename

- Each symbol through Serena's `rename_symbol`, each module and its test modules moved after it, `tach.toml`,
  `vulture_whitelist.py`, the ast-grep rules and tests, the `.claude/rules/*.md` that name it following; then the
  strings and the prose no rename reaches: docstrings, comments, log and error texts, templates, the living documents
  (`.claude/CLAUDE.md`, `.claude/rules/`, `agents/workflow.md`, `agents/reviews/`, `BACKLOG.md`, `README.md`,
  `SECURITY.md`), the operator's site (`docs/`, in French, its own words for the term included) and the glossary's row.
- Serena's blind spots (`.claude/rules/serena.md`, and below): a rename also reaches the dated scripts of
  `agents/reference/`, which go back as they were; a `case X(field=...)` pattern, a call through a `dict[str, Any]` or an
  import alias does not follow; every rename runs before any other edit, checked with `git diff --word-diff`, then
  `uv run ruff check` before `poe fix`, then mypy strict on src and tests.
- The glossary's row is renamed with its term, its text following; block 30 alone decides which rows stay (D7).
- A test module renamed after its unit keeps its tests and assertions; no test is added but the ones a block names.

### Block 10, the renames inside the code

- The spec in the block's first commit. Each rename below is one commit, in this order, so that a name two of them
  touch takes both (`_source_naming_display` becomes `_source_under_name_view_model`).
- No text the operator reads changes here: a log line's, a notification's, a refusal's, a webui label's text stays as
  it is, block 20 changing it; an identifier inside an f-string is renamed, its printed text unchanged.

#### Source observation

- `SourcePoint` → `SourceObservation`, `LatestPoint` → `LatestSourceObservation`, `EarlierPoints` →
  `EarlierSourceObservations`; the ports `SourcePointReader`, `SourcePointWriter` → `SourceObservationReader`,
  `SourceObservationWriter`; `SqliteSourcePointStore` → `SqliteSourceObservationStore`, `FakeSourcePointStore` →
  `FakeSourceObservationStore`, the contract `SourcePointStoreContract` → `SourceObservationStoreContract`.
- Methods and locals keep the qualifier, beside `ObservationReader.read_latest_observation` and
  `ObservationWriter.record_observation`, a file's: `record_points` → `record_source_observations`,
  `read_latest_point` → `read_latest_source_observation`, `read_earlier_points` → `read_earlier_source_observations`,
  `has_useful_point` → `has_useful_source_observation`, `has_points_before` → `has_source_observations_before`;
  `source_point_*`, `latest_point`, `earlier_points` likewise; a "point" of a source in prose, French « point »
  included, becomes an observation.
- The 17 citations "(source points spec, D...)" name the dated spec by its file,
  `2026-10-13-append-only-source-points.md`.
- The table is already `source_observations`: no migration.
- Glossary: `source point` → `source observation`, telling it from a file's `observation`; `latest point` →
  `latest source observation`.

#### File evaluator

- `FileJudge` → `FileEvaluator`, `file_judge.py` → `file_evaluator.py`; `rejudge` → `evaluate`; `file_judge`
  parameters and attributes → `file_evaluator`; the matcher's "judge" in prose, the site's « juge des fichiers »
  included → "evaluate" (a veto evaluated on every name), the tests' `judged=` → `evaluated=`. A health rule and the
  supervisor still judge, in the word's plain sense. The reevaluation's line: block 20.
- Glossary: `file judge` → `file evaluator`; `cataloguer` and `reevaluation` say evaluate.

#### Source under name

- `SourceNaming` → `SourceUnderName`; `SourceHistory.source_namings` → `source_under_names` (one source under its
  names), `SourceNameHistory.source_namings` → `sources_under_name` (the sources under one name), not a bare `names`
  beside a filename, which the glossary's `source` row forbids; the webui's keys `names` and `sources` stay;
  `_source_namings`, `_source_naming`, `_source_naming_display` after them.
- Glossary: `source naming` → `source under name`; `source history` and `source name history` follow.

#### Dependency

- `channel_parts` → `channel_dependencies`, `service_parts` → `service_dependencies`, `part_name` →
  `dependency_name`; "part" for an external dependency in prose → "dependency", in French « dépendance ».
- Glossary: `external dependency` loses its clause making `part` its plain word; `watched function`'s Never follows.

#### Jobs and iterations

- `Work` → `Job`, `work.py` → `job.py`, `SupervisedWork` → `SupervisedJob`, `AmuleWorkTimeLimits` →
  `AmuleJobTimeLimits`, `work_time_limits.py` → `job_time_limits.py`, `TurnTimeoutError` → `IterationTimeoutError`,
  `WorkBugsAlert`, `WorkBugsAlertEnded` → `JobBugsAlert`, `JobBugsAlertEnded`; `wait_for_next_turn` →
  `wait_for_next_iteration`; `run_once` stays; `CrawlComposer.works` → `jobs`; `work_name` → `job_name`,
  `_works`, `_notifier_works`, `took_a_turn`, `_latest_turn_started_at`, `_turn_taken`, `_WorkTurns`, `taking_turns`,
  `_take_turns`, `_take_turn` after the same words. `SearchWorker` stays, a worker being plain. The bugs alert's
  texts: block 20.
- A job called a loop in prose (D5) → a job: "the download loop", the `wake` row ("wakes the loop waiting on a
  `WakeSubject`"), `waker.py`, `wake_subject.py`, `sqlite_tracked_download_store.py`, the site's « boucle de
  téléchargement »; asyncio's event loop stays a loop (Corrected: and its turn a turn, the holistic review's F4). The
  log's two lines: block 20.
- The site's « tour » → « itération », its `Work` → « job ».
- Glossary: `work`, `turn` → `job`, `iteration`, its Never adding a CI job; `supervisor`, `time limit`, `bugs rule`,
  `notifier's work`, `webui thread watch`, `searches failed`, `sends failed` follow.

#### Watched activity

- `WatchedFunction` → `WatchedActivity`, `FunctionProgress` → `ActivityProgress`, `watched_function`,
  `function_progress` likewise, the field `function` of `ProgressStalledAlert` and `ProgressStalledAlertEnded` and its
  locals → `activity`; `WatchedCrawl` and `WatchedDownloads` stay; the site's « fonction(s) surveillée(s) » too. The site's « fonction sans progrès » →
  « activité sans progrès ».
- Glossary: `watched function` → `watched activity`; `stall` follows.

#### Circles

- "ring" → "circle" in `.claude/CLAUDE.md`'s Hard rules, the glossary, the rules, the docstrings, the tests' names and
  texts and the ast-grep and tach comments; « anneau » → « cercle » on the site. `layer` stays tach's word for the
  parts of `application`.

#### Shutdown request

- `RunStateReader`, `RunStateWriter` → `ShutdownRequestReader`, `ShutdownRequestWriter`; `AsyncioRunStateStore` →
  `AsyncioShutdownRequestStore`; `FakeRunStateStore` → `FakeShutdownRequestStore`; the contract after them;
  `run_state_reader`, `run_state_writer`, `run_state_store`, `_run_state` → `shutdown_request_*`; the modules and
  `tach.toml` after them. `ShutdownRequester`, the driving port, stays.
- Glossary: `run state` → `shutdown request`.

#### Code rules

- `SourceRuleReader` → `CodeRuleReader`, `FilesystemSourceRuleReader` → `FilesystemCodeRuleReader`,
  `read_source_rule_ids` → `read_code_rule_ids`, `source_rule_ids` → `code_rule_ids`; the poe task
  `vex-source-claims` → `vex-code-claims`; the CI steps "VEX source claims hold" (`pr.yml`) and "Gate that our source
  never reaches the exempted code paths" (`release.yml`) say code, no job renamed, so the required check
  `validate / gate` is untouched; `SECURITY.md`'s "The source claims"; a source premise → a code premise; the site's
  « règles source », « claims de source ».
- Glossary: `source rule` → `code rule`, its Never parting it from a gate rule of `ast-grep/rules/`, which checks a
  code pattern; `claim` and `premise` follow.

#### View models

- Every `<Thing>Display` → `<Thing>ViewModel`, `displays.py` → `view_models.py`, each function returning one,
  `_<thing>_display` → `_<thing>_view_model`, a field holding them after them (`decisions_display`, a tuple of
  `DecisionCellViewModel` → `decision_cells`); `template_checks`' prose follows. A display as the act of showing a page
  stays a verb, and a field or a function giving a formatted text (`size_display`, `tier_display`,
  `_resolve_target_display`) stays, its name saying what it holds.
- Glossary: `display` → `view model`, its Never keeping `view`.

#### Decision

- "verdict" for a matcher's decision → "decision": the docstrings and comments of the decision store, its ports, the
  cataloguer, the engine and the download candidate, the site's pages. The search's log line: block 20.
  `DownloadVerdict` stays (section 6).

### Block 20, what the operator sees

#### Source server

- `ContactPoint` → `SourceServer`, its field `server` → `address`; `parse_contact_point(network, *, server=...)` →
  `parse_source_server(network, *, address=...)`; the mapper's `_contact_point` → `_source_server`; the field
  `contact_point` of `SourceReading`, `SharingPeriod` and the webui's sharing period → `server`; the `ValueError` "a
  ... contact point is ..." → "a ... server is ...".
- Catalog migration `0016`: `ALTER TABLE source_variants RENAME COLUMN contact_point TO server;`, no copy before it,
  as `0012`. The copier's and the stores' SQL follow. `source_content_hash` hashes its values by position, so every
  hash stays.
- The webui's column "Contact point" → "Server" on the file, source and name pages.
- `docs/migration-4x.md`, "Ce qui change": the column renamed, and the pages' column. (Corrected: no step, since no 4.x
  catalog has `source_variants` and no 4.x webui the source and name pages; the guide gives the file page's "Matched
  conditions:" instead, the holistic review's F3.)
- Glossary: `contact point` → `source server`, its Never kept (a peer's address, which the catalog never stores).
- Tests: `0016` renames the column of a catalog at `0015`, `contact_point` then absent and a row's value carried to
  `server`; the same source reading recorded after `0016` finds its variant and adds no `source_variants` row.

#### Matcher conditions

- `matcher.yml`: `tokens:` → `conditions:`, `{ token: <name> }` → `{ condition: <name> }`; `deploy/matcher.yml` and
  every matcher a test writes follow (`test_yaml_loader.py`, `test_crawler_config.py`, `test_command_line.py`'s broken
  matcher, `test_config_problem.py`'s key path, `test_matching_read.py`, `test_describe_file.py`), the 4.1.0 fixtures
  (`tests/fixtures`, `shipped_4_1_0.py`) staying what 4.1.0 shipped. The old keys are refused, `validate-config` printing
  `<file>: tokens: was renamed 'conditions', rename it in matcher.yml`, and likewise `token`, through `renamed_key` as
  `min` is. A 4.1.0 file's other refusals under `tokens` show once the key is renamed (section 6):
  `shipped_4_1_0.PROBLEMS` and its test follow, and the guide's step says to run `validate-config` again.
- `TokenReference` → `ConditionReference`, `TokenDefinition` → `ConditionDefinition`, `TokenExpression` →
  `ConditionExpression` (a bare `Expression` would read as a regular expression's, a bare `Condition` sit beside
  `threading.Condition`, which three test doubles use), `_TokenSchema`, `_TokenReferenceSchema`,
  `_TokenReferenceKeysSchema` → `_Condition...`; `token_name`, `matcher_by_token_name`, `resolve_token`,
  `token_definition`, `token_citations`, `token_type`, `token_shape`, `_unknown_token`, `tokens_matched`,
  `explanation_tokens_matched`, `TokenCoverageViewModel` (block 10's name) likewise.
- The matcher's refusals say condition, in their seven texts ("a leaf token has exactly one type-key", "unknown token
  shape", "exactly one token expression (all/any/not) expected", "references the unknown token", "can only override a
  coverage token", "same token as vetoes[...]", "resolves through N levels of tokens, past the bound") and in the key
  paths they print, `tokens.<name>` → `conditions.<name>`, `<key>.token` → `<key>.condition`; the file page's "Matched
  tokens:" → "Matched conditions:".
- Out of scope: every other token, an authentication's (amuleapi's `include_token`, apprise, the webhooks,
  `amule_bump`, CI). The normalizer's piece of text is the glossary's `word`: the tests and comments that call it a
  token or name `tokenize`, the function being `split_words`, say word (fixed in place).
- `docs/migration-4x.md`: the `matcher.yml` step beside `min`'s, quoting the printed refusal; its stale quotes of the
  `tag` and `min` refusals ("key 'tag' was renamed", "token 'title_hit': key 'min'") take the printed form too (fixed
  in place). `.claude/rules/matching.md` and the site's pages on the matcher follow.
- "condition" in the health sense left in the `health alert` row ("named after their subject and condition") and in
  `docs/contributing/architecture.md` says rule.
- Glossary: `token` → `condition`, `token expression` → `condition expression`, the latter's Never losing
  `condition`; `word`'s Never keeps `token`.
- Tests: the two refusals, each naming its new key, in `test_matcher_config_schema_renamed_keys.py`.

#### The texts of the log and the notifications

- The reevaluation's line, logged and relayed to the operations: "Reevaluation: N files judged, ..." → "N files
  evaluated, ...", both forms.
- The bugs alert and its end: "{job}: a bug at each of its latest N iterations", "cause: see this job's lines in the
  log", "{job}: N iterations in a row without a bug"; `/health` and the Node page, which name an open alert by its
  message, follow.
- The search's line "N verdict(s) changed" → "N decision(s) changed".
- A job called a loop: "tolerated, the loops retry" → "the jobs retry", "download loop armed" → "download jobs armed".
- `docs/migration-4x.md`'s log lines bullet names each changed line; the tests reading these texts follow.

### Block 30, the workflow's words, the glossary and the rule

#### The workflow's plain words

- `agents/workflow.md`: the section "Defect classes" becomes "Adjacent defects", each named after what happens to it:
  fixed in place, asked (stops the teammate), backlogged; every "class 1", "class 2", "class 3" and "defect class"
  follows, in the workflow and `.claude/CLAUDE.md`. The Vocabulary's item on tier and defect
  class keeps tier alone. Wrap's "fix-backs" → "the fixes made to a lower block".

#### The glossary and the rule

- `.claude/rules/glossary.md`'s header: a word enters when it fixes one meaning among several the project could read,
  or when it is a coined term kept as indispensable; a class name calls for no row.
- Its rows go where they only restate a class or constant name: `reported file`, `cataloguer`, `retraction`,
  `file history`, `dated decision`, `sharing period`, `catalog entry`, `known source`, `source history`,
  `source name history`, `search text`, `download status`, `node state`, `query answer`, `latest search start`,
  `backoff saver`, `open alert`, `detail`, `health transition`, `node health`, `inaccessible path`, `searches failed`,
  `password refused`, `sends failed`, `supervisor`, `webui thread watch`, `served webui`, `loop watchdog`, `ticker`,
  `event dispatch`, `notification outbox`, `notification refused`, `config problem`, `error_label` (the inventory's 34);
  and `first useful`, `bugs rule`, `notifier's work`. The renamed rows, read against the same rule:
  `source observation` stays, telling a source's from a file's `observation`; `source server` stays, telling the
  server a source is logged on to from a peer's address; `condition expression` merges into `condition`;
  `latest source observation`, `file evaluator`, `source under name`, `watched activity`, `shutdown request` go;
  `job, iteration`, `circle`, `code rule`, `view model` stay. `detected` stays, telling a rule's case from a failure
  or an outcome.
- New rows for two coined terms kept: `variant` (a set of reported values stored once, its tables'), `Kad word`.
- `.claude/CLAUDE.md`'s Naming gains: "**No coined term**: a new name takes a plain English word, the domain's or the
  literature's; a word of the project's own only when nothing plainer says it, with its glossary row."
- `agents/reviews/spec.md`'s item "a new concept gets its glossary line in the same lot" becomes: every name a
  decision introduces follows `.claude/CLAUDE.md`'s Naming, its no coined term included, and enters the glossary only
  as its header allows. `agents/reviews/holistic.md`'s item 12 adds a coined term the diff introduces as a finding.
- The five stale `AGENTS.md` of the two reviews say `.claude/CLAUDE.md` (fixed in place).
- `BACKLOG.md`: the entry "An inventory of the coined terms" deleted; the Features entry on a JSON Schema of the two
  config files written (section 6).

### Block 40, closing

- The holistic review's findings, `BACKLOG.md` reconciled, the handoff.

## Appendix B. Acceptance, in detail

- **Each term gone**: from the repository's root, each command prints nothing once the lot is merged, so any line it
  prints fails the lot; today each prints the count of appendix C. Each leaves out the dated records, the migrations'
  scripts, and the lines a correct lot keeps: `docs/migration-4x.md` (which quotes the old column, keys and texts),
  `0016` and its test, block 20's refusal tests (`test_matcher_config_schema_renamed_keys.py`) and its `renamed_key`
  entries, `DownloadVerdict` and its module; and the plain uses the Sonnet agent sampled, each by a path or a text it
  names (an authentication's token, asyncio's event loop, "in turn", a teammate's turn, a field of formatted text).
  The citations of the dated source points spec, rewritten to its file name, no longer match. Written at `0732fde3`,
  one shell line each:

```bash
# Source point, block 10 (Corrected: `\bce point`, since `ce point` matched inside every "source point")
git grep -nP '(?<![[:alpha:]])(?<!contact[ _])(?<!source-)[Pp]oints?(?![[:alpha:]])|SourcePoint|LatestPoint|EarlierPoints' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!docs/high-id.md' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' | grep -vP "points? d'(entrée|accès|montage)|[Pp]oints? de (contrôle|montage|non-retour|vue)|Points clés|mount point|entry.point|points? of use|points? (at|to|back|the|inward|Grype)\b|dispatch point|no point|\bce point|code point|where every problem points|problems? points?\b|link points|that point|unverified points|merge_points_an_output|merge_points_|Imports point|the point of|points Grype|point Grype|at point"
# Contact point, block 20
git grep -niE 'contact[ _]?points?' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!docs/migration-4x.md' ':!**/*0016*' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations'
# File judge (the matcher's "judge"), block 10 (Corrected: the exclusion says "Each job judged", block 10's text)
git grep -niE 'judg|jug[ée]|juge' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!docs/migration-4x.md' ':!packages/crawler/tests/fixtures' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' ':!agents/reviews' ':!docs/limits.md' ':!packages/crawler/src/p2pwatch/domain/health' ':!packages/crawler/src/p2pwatch/domain/download/disk_space.py' ':!packages/crawler/src/p2pwatch/domain/status_reading.py' ':!packages/crawler/src/p2pwatch/domain/observability/notification_sends.py' ':!packages/crawler/src/p2pwatch/application/steps/supervisor.py' | grep -vE 'glossary.md:[0-9]+:\| `(health rule|external dependency|bugs rule|supervisor)`|architecture.md:[0-9]+:.*(juger si un téléchargement|`Supervisor` juge)|test_supervisor.py:[0-9]+:.*Each job judged|notifier.py:[0-9]+:.*the node judges'
# Source naming, block 10
git grep -niE 'source[ _]?namings?' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations'
# Token, block 20
git grep -niE 'token' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' ':!docs/migration-4x.md' ':!packages/amule' ':!packages/amule_bump' ':!.github' ':!tests/faults' ':!ast-grep' ':!deploy/crawler.yml' ':!packages/crawler/tests/fixtures' ':!packages/crawler/tests/integration' ':!packages/crawler/tests/fakes' ':!packages/crawler/src/p2pwatch/adapters/driven/amule_api' ':!packages/crawler/tests/adapters/driven/amule_api' ':!packages/crawler/src/p2pwatch/adapters/driven/observability' ':!packages/crawler/tests/adapters/driven/observability' ':!packages/crawler/tests/adapters/driven/config/test_interpolation.py' ':!packages/crawler/tests/support/adapters/driven/config/shipped_4_1_0.py' ':!packages/crawler/tests/adapters/driven/config/test_matcher_config_schema_renamed_keys.py' ':!docs/contributing/testing.md' ':!docs/contributing/amule-bump.md' ':!docs/verify-image.md' ':!docs/troubleshooting.md' ':!.claude/rules/amuleapi.md' | grep -vE 'include_token|_TOKEN|webhook-token|operations-token|community-token|EC token|glossary.md:[0-9]+:\| `word`|CSRF token|webhook.s token|renamed_key\("conditions?"'
# Part (an external dependency), block 10 (Corrected: « part par » at a line's end excluded too)
git grep -nP '(?<![[:alpha:]])_?[Pp]arts?(?![[:alpha:]])|[a-z]_parts?\b|\bparts?_[a-z]|(?<![[:alpha:]])[Pp]arties?(?![[:alpha:]])' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters' ':!packages/crawler/tests/adapters' ':!packages/crawler/src/p2pwatch/domain/matching' ':!packages/crawler/tests/domain/matching' ':!packages/crawler/tests/fixtures' ':!packages/crawler/tests/support' ':!packages/crawler/tests/test_*' ':!packages/crawler/src/p2pwatch/domain/config_problem.py' ':!packages/crawler/tests/domain/test_config_problem.py' ':!packages/crawler/pyproject.toml' ':!packages/amule' ':!packages/amule_bump' ':!packages/vex_checks' ':!packages/coverage_checks' ':!packages/pytest_settings' ':!deploy' ':!agents/reviews' ':!docs/legal.md' ':!docs/high-id.md' ':!docs/install.md' ':!docs/operate.md' ':!docs/troubleshooting.md' ':!docs/contributing/testing.md' ':!docs/contributing/amule-bump.md' | grep -vE 'concentric|À part|à part|fait partie|architecture.md:[0-9]+: *(.*[[:space:]])?part (après|au|même|par)( |$)'
# Work and turn, and a job called a loop, block 10 (Corrected: "turn once", "turns on" and "next turn tries" no
# longer excluded, but the operator's "turns on"; the event loop's turn excluded: the holistic review's F2, F4)
git grep -nP '(?<![[:alpha:]])_*(?:Work|work|Turn|turn)s?(?![[:alpha:]])|[[:alpha:]_](?:Work|Turn)(?:s|[A-Z_])|[a-z]_(?:work|turn)s?(?![a-z])|(?<![[:alpha:]])(?:work|turn)_|Turns?[A-Z]|(?<![[:alpha:]])tours?(?![[:alpha:]])|download loops?|loops retry|wakes the loop|in-process loops|the loop (persists|reconcil)|per loop that waits|The loop a|boucles? de téléchargement' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' ':!packages/vex_checks' ':!packages/template_checks' ':!packages/coverage_checks' ':!packages/amule' ':!packages/amule_bump' ':!packages/pytest_settings' ':!deploy' ':!.github' ':!ast-grep'  ':!packages/crawler/tests/fixtures' ':!packages/crawler/tests/integration' ':!packages/crawler/tests/adapters/driven/test_faulthandler_exit_timer.py' ':!packages/crawler/tests/adapters/driven/persistence_sqlite/test_sqlite_database_connector.py' ':!packages/crawler/src/p2pwatch/adapters/driven/threading_ticker.py' ':!packages/crawler/src/p2pwatch/adapters/driving/webui/format.py' ':!SECURITY.md' ':!docs/contributing/testing.md' ':!docs/migration-4x.md' | grep -vE 'turns? out|turns? (healthy|off|recursive)\b|operator turns on|in turn|à tour de rôle|it works|[Ww]orks (when|whether|both|only)|work moves|work session|workflow|what a fixer|turn_the_loop|work around|loses work|take turns|first turn\b|to_thread\(work\)|loop.s (first|next) turn|event loop.s turn|loop turns|tour de boucle|au tour suivant|ed2k rules take turns|unrelated to the work|loss of work|spend turns|the work if it is false|à son tour|turns_healthy|a link works|work someone|ends its turn|its work committed'
# Watched function, block 10
{ git grep -niE "watched[ _]?functions?|function[ _]?progress|fonctions? (surveillées?|sans progrès|qui ne progress|ne progress)|de ses fonctions|d'une fonction( |$)|fonctions? surveill" -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!docs/migration-4x.md' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' | grep -v '_ReleaseWatchedFunction'; git grep -nP '(?<![[:alpha:]_])function(?![[:alpha:]_])' -- $(git grep -lE 'ProgressStalledAlert' -- packages); }
# Ring, block 10
git grep -nP '(?<![[:alpha:]])(?i:rings?)(?![[:alpha:]])|(?<![[:alpha:]])[Aa]nneaux?(?![[:alpha:]])' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' | grep -vE '20-entry ring'
# Run state, block 10
git grep -nP 'RunState|(?i:(?<![[:alpha:]])run[ _]?state)' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations'
# Source rule, premise, claim, block 10 (Corrected: excludes `"source-claims"`, a former subcommand a test proves gone)
git grep -niE "source[ _-]?(rules?|premises?|claims?)|règles? source|claims? de source|prémisses? (de )?source|premisses? (de )?source" -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' | grep -v 'test_argparse_command_line.py:[0-9]*:.*"source-claims"'
# Display, block 10
git grep -nE 'a `<Thing>Display`|[A-Z][A-Za-z]*Display\b|\bdisplays\b|Displays|(^|[^a-z_])_[a-z_]+_display\b|_display\(|decisions_display' -- packages .claude docs ':!packages/crawler/tests/fixtures' | grep -v '_resolve_target_display'
# Verdict, block 10
git grep -niE 'verdict' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!docs/migration-4x.md' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations' ':!packages/crawler/src/p2pwatch/domain/download/policy.py' ':!packages/crawler/tests/domain/download/test_policy.py' ':!packages/crawler/src/p2pwatch/application/steps/download_decider.py' ':!packages/crawler/tests/application/steps/test_download_cycle.py' | grep -vE "release.yml:[0-9]+:.*gets its verdict|pyproject.toml:[0-9]+:.*each case's verdict|reviews/spec.md:[0-9]+:.*whatever your verdict"
# Defect classes and fix-back, block 30
git grep -niE 'defect[ -]?class(es)?|fix-backs?|fixbacks?|takes its class|\bclass(es)? ?[123]\b' -- . ':!agents/specs' ':!agents/plans' ':!agents/handoffs' ':!agents/reference' ':!uv.lock' ':!LICENSE' ':!packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations'
```

- **The dated records and the migrations untouched**: `git diff --name-only main...<top branch> -- agents/specs
  agents/plans agents/handoffs agents/reference packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations`
  lists only this spec, the lot's handoff and `0016_*.sql`.
- **`matcher.yml`'s old keys**: block 20's two tests, each refusal's message naming its new key; against `main`, the
  file with `conditions:` is refused instead.
- **The column**: block 20's migration test; `sqlite3 <catalog> 'PRAGMA table_info(source_variants)'` lists `server`.
- **The hashes**: the variants' existing tests pass unchanged, a source variant's hash computed before and after the
  rename equal.
- **The glossary**: ``grep -c '^| `' .claude/rules/glossary.md`` prints 110 today and 69 after block 30: 37 rows
  removed, 6 renamed rows removed or merged, 2 added. (Corrected: 68 after block 40, the allowed abbreviations moved
  to `.claude/CLAUDE.md`'s Naming, the holistic review's F8.)
- **What must not change**: per package, the number of tests `uv run pytest --collect-only -q -m ''` collects, against
  the block's parent, the same but for the tests a block adds; per test file, paired with its new name, the count of
  `assert` and `pytest.raises` the same.

## Appendix C. Facts

Measured at `0732fde3`, from the repository's root.

| Fact | Command | Result |
|---|---|---|
| Glossary rows | appendix B's glossary command | 110 |
| Rows that only restate a class or constant name | the inventory's reading, listed in appendix A, block 30 | 34 |
| The spec review asks a row per concept | `grep -n 'glossary line' agents/reviews/spec.md` | line 86 |
| A source variant's hash takes its values by position | `sed -n 46,50p` and `sed -n 84,108p packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/variants.py` | a JSON list, no column name |
| A column rename needs no copy before it | `head -2 packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations/catalog/0012_column_names.sql` | "RENAME COLUMN rewrites the schema ... no copy before it" |
| The latest catalog migration | `ls packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/migrations/catalog \| tail -1` | `0015_decision_micros.sql` |
| A renamed `matcher.yml` key is refused | `grep -n renamed_key packages/crawler/src/p2pwatch/adapters/driven/config/matcher_config_schema.py` | `min` → `min_coverage` |
| A merge never migrates a source | `grep -n 'never migrates' packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/sqlite_catalog_copier.py` | the refusal at another schema version |
| No metric name or label holds a renamed term | `grep -c 'exposed_name="p2pwatch_' packages/crawler/src/p2pwatch/domain/observability/node_metric.py` | 12 names, none |
| Occurrences per term, appendix B's commands | each command piped to `wc -l`, the Sonnet agent's | source point 659, contact point 92, file judge (the matcher's "judge") 106, source naming 63, token 467, part (an external dependency) 74, work and turn, and a job called a loop 561, watched function 139, ring 50, run state 186, source rule, premise, claim 108, display 192, verdict 42, defect classes and fix-back 10 |
