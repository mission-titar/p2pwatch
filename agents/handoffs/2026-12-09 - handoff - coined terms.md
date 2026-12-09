# Handoff: the coined terms replaced by plain words (tier Spec)

Drafted by block 30's teammate from the block reports (#922, #923, the collapsed "Block report" of each pull request
body) and its own, corrected by the closing block's (40) with the holistic review
(`.reviews/coined-terms-holistic.md`). Spec: `agents/specs/2026-12-09-coined-terms.md`, decisions D1 to D8, shipping
`BACKLOG.md`'s "An inventory of the coined terms" (Debt), entered by
`agents/specs/2026-12-07-composition-composers-and-connection-scopes.md` section 6. It replaces lot 4b's rename of the
matcher's `Condition` to `TokenExpression`, the glossary's scope, the spec review's glossary line per concept and the
workflow's defect classes (section 6, "Decisions replaced"). The lot's base is `main` at `0732fde3`.

## Current state

- **Every coined term of D1 gives way to a plain word** in the code, the living documents and the operator's site
  (blocks 10, 20, the last ten lines in 40): `SourceObservation`, `SourceServer`, `FileEvaluator.evaluate`,
  `SourceUnderName`, dependency, `ConditionExpression` and condition, `Job` and iteration, `WatchedActivity`, circle,
  `ShutdownRequestReader` and `ShutdownRequestWriter`, code rule, `<Thing>ViewModel`, decision. `DownloadVerdict` keeps
  its word (section 6); the event loop's turn stays a turn (« tour »), a job's being an iteration.
- **Appendix B's fourteen commands print nothing at block 40's tip** (2026-12-09), five of them corrected where an
  exclusion missed a kept line or hid a coined one, each marked `(Corrected: ...)` in the spec; each corrected
  exclusion probed with the lines it must print ("a source point", "each turn once", "turns on the virtual loop", "the
  next turn tries again"). A two-word term split by a line break escapes every one of them: an accepted limit
  (section 6).
- **What the operator sees changed in one block** (D4, block 20), each change a 4.x node sees with its step in
  `docs/migration-4x.md`: `matcher.yml` says `conditions:` and `{ condition: <name> }`, the old keys refused through
  `renamed_key`, each refusal naming the new key; the matcher's refusals say condition, their key paths
  `conditions.<name>`; the file page says "Matched conditions"; the log and the operations alerts say evaluated,
  decision(s), job and iteration, `/health` and the Node page following the bugs alert's message. Catalog migration
  `0016` renames `source_variants.contact_point` to `server` with no copy before it, every `content_hash` unchanged,
  and the file, source and name pages say "Server": no 4.x node has the column or the source and name pages, so the
  guide gives them no step (block 40, F3).
- **The glossary holds 68 rows** (appendix B's command; 110 at the base, 69 at block 30): its header lets a word in when
  a reader would misread it without its row, one meaning among several or a coined term kept, a class name calling
  for none; the 37 rows restating a class or constant name went, `condition expression` merged into `condition`, the
  five renamed rows that only restated their class went, and `variant` and `Kad word` gained theirs (D3, D7). The
  allowed abbreviations, a list rather than a word, moved into `.claude/CLAUDE.md`'s Naming bullet that uses them
  (block 40, F8).
- **`.claude/CLAUDE.md`'s Naming refuses a coined term** (D8, block 30), and both reviews check every new name against
  it: the spec review's item no longer asks a glossary row per concept, the holistic review's item 12 reports a coined
  term the diff introduces.
- **The workflow names an adjacent defect after what happens to it** (D6, block 30): fixed in place, asked, or
  backlogged, in the section "Adjacent defects"; a fix-back is "a fix made to a lower block"; the Vocabulary keeps
  tier alone.

## Accepted limits

The spec's section 6 (the operator's choices, 2026-12-09, and block 40's):

- The dated records (`agents/specs`, `agents/plans`, `agents/handoffs`, `agents/reference`) and the migrations up to
  `0015` keep the old terms.
- The download policy's answer stays a `DownloadVerdict`, no decision of the matcher's.
- No automated check sees a new coined term: the two reviews do (D8), as the operator chose over a gate's list.
- A merge refuses a source catalog at `0015`, as for every migration, until a node of this lot has opened it.
- A 4.1.0 `matcher.yml` refused for its `tokens` key shows its other refusals under that key on a second run, once the
  key is renamed; the guide says to run `validate-config` again.
- Appendix B's commands read one line at a time: a term split by a line break escapes them (block 40, F2).

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #922 | `refactor/coined-terms-renamed` | every rename but server and condition, no text the operator reads; the spec; past both bounds, approved on its row | 3 179, 196 (2 130, 285 at most) |
| 20 | #923 | `refactor/what-the-operator-sees` | server and condition, with the catalog's column and `matcher.yml`'s keys; the log's and the notifications' texts; past both bounds, approved on its row | 867, 80 (700, 70 at most) |
| 30 | #925 | `docs/glossary-entry-rule` | the workflow's adjacent defects, the glossary cut down, the Naming rule, the reviews, the backlog; this draft | 96, 6 (97, 6) |
| 40 | not opened | `docs/coined-terms-wrap` | closing block: the holistic findings, the spec's appendix B corrected, this handoff; past the 20-file bound, held for the operator | 206, 24 (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot at block 40's tip: 232 files, +3 748 / -3 232 outside `agents/`
  (`git diff --shortstat main...HEAD -- . ':!agents'`, 2026-12-09).
- **Departures, per block** (each as its report states it):
  - **10**: over the estimate, docstrings and comments reflowed under 100 columns once the longer words landed, and
    the import blocks `poe fix` re-sorted. The periods' SQL CTE `points` became `window_observations`, since one named
    `source_observations` would shadow its own table; `test_combinators`' constant matcher holds a `result`, a boolean
    match rather than a decision; vex_checks' `ClaimProblem` messages say "code rule" (CI output, not the operator's);
    the glossary's `fake` row says "a double that behaves as its port promises", the command flagging "works"; the
    site's Kad and port-sync « tour de sondage » became « sondage »; eight test names shortened to stay under 100
    columns, three reworded where the mechanical word read wrong (`..._before_it_is_recorded`,
    `..._makes_its_dependency_fail`, `..._hold_the_size_and_latest_seen_texts`). Two texts the operator can read
    changed here, which appendix A gives to block 20 (F9): the `RuntimeError` "file ... evaluated without an
    observation", logged with its trace as a bug, and the shipped `deploy/matcher.yml`'s comment "evaluated on every
    name" (`a2a6cb91`).
  - **20**: the guide's log bullet names the four lines a 4.x node printed otherwise, with their 4.x form; the bugs
    alert has no 4.x form, so the guide does not list it. Names the spec does not list but the contact point command
    reaches: `_CONTACT_POINTS` → `_SOURCE_SERVERS`, `_draw_contact_point` → `_draw_source_server`, `_is_ed2k_server`'s
    parameter → `address`. `0014`'s migration test takes a new `insert_v13_source_variant` (`older_catalog.py`) naming
    neither column; `0016`'s test writes its version-15 row itself. The glossary's `condition expression` said Never
    "a bare `expression`, a regular expression's", which block 30 merged into `condition`. Fixed in place: the guide's
    « la boucle de téléchargement » in the log bullet says « le suivi des téléchargements ».
  - **30**: `.claude/CLAUDE.md`'s sentence on the glossary, "(the shared words, ...)", follows the header's new scope
    (D7), which appendix A does not list. The header states one rule, a word a reader would misread without its row,
    its two cases the spec's. The new rows' Never: `variant` parted from a compose variant, direct or VPN, the other
    meaning `.claude/rules/amuleapi.md` and `.claude/rules/deploy.md` use; `Kad word` from a `keyword` and Kad's
    `target`. The workflow's numbered classes became three bullets named "Fixed in place", "Asked" and "Backlogged".
    Fixed in place: the `wall clock` row's "every stamp ... a display carries" says view model, a display of block 10
    that the display command misses in the singular.
  - **40**: F8 took the review's second option, the abbreviations moved beside the rule that uses them rather than a
    header clause admitting them. The authentication error says `ClientAuthError`'s own words, "a config problem,
    which no retry repairs", rather than "not a job's case", its test `test_auth_error_is_not_an_unreachable_error`,
    what it asserts; the site's download job is « le suivi des téléchargements », its word elsewhere, rather than « le
    job »; "the next iteration retries" keeps the comment under 100 columns. The glossary's `job, iteration` row's
    Never adds the event loop's turn (F4). F11's reflow pushes each long line's overflow down its paragraph, which
    rewraps the paragraph's end: 151 of the block's 206 lines. Fixed in place: the guide's `raw_meta` bullet named
    `observation_variants` and `source_variants`, tables no 4.x catalog has; 4.1.0 kept `raw_meta` in
    `file_observations` (`v4.1.0:.../migrations/catalog/0001_initial.sql`), so it now says the column is `raw_metadata`
    in `observation_variants`.

## The holistic review's findings, and their exits

`.reviews/coined-terms-holistic.md` (gitignored), over `origin/main...origin/docs/glossary-entry-rule` at `88a46922`:
0 CRITICAL, 2 MAJOR, 9 MINOR, each fixed in block 40 but F9, accepted.

| # | Finding | Exit |
|---|---|---|
| F1 | MAJOR. The run state rename (`31b78719`) replaced `run_state` inside `unrun_statements`: `Shortfall.unshutdown_requestments` beside `unrun_branches` | fixed: the field and the local renamed back through Serena's `rename_symbol`, the dataclass keywords by hand, Serena following none; `coverage_checks` is `main`'s again |
| F2 | MAJOR. Ten lines in nine files still said a D1 term: a job's "turn" three times, "the download loop", "the run state", "the source rules" twice, « la boucle » (the download job), an auth error "not a loop case" and its test; hidden by exclusions broader than their phrase and by terms split by a line break | fixed: "each iteration", "runs their iterations", "the next iteration retries", "wakes the download job", "the shutdown request set", "the code rules", « le suivi des téléchargements doit retrouver le fichier », the auth error and its test (block 40's departures); appendix B's work command corrected, the split term an accepted limit; the current state's claims corrected |
| F3 | The guide's `contact_point` step concerns no 4.x node; the file page's "Matched tokens:" unmentioned; "une référence `{ token: … }` d'une règle" narrower than the refusal | fixed: the step dropped, the file page's `Matched conditions:` beside the `matcher.yml` step, "d'une règle" dropped; spec marked (appendix A, block 20). The `raw_meta` bullet the review names as an adjacent defect: fixed in place (block 40's departures) |
| F4 | "Iteration" also named the event loop's turn, at five places | fixed: each says turn again (« tour »), as `main` did; the glossary's `job, iteration` row parts them; spec marked (appendix A, block 10), the work command excluding the event loop's turn |
| F5 | No test read the "Server" header | fixed: `<th>Server</th>` asserted in the file, source and name pages' tests, watched failing against "Contact point" |
| F6 | `condition`'s Never, "a word of a text", carried from `token` | fixed: "a health rule's case; a bare `Condition` class, `threading.Condition`'s name; a bare `expression` ..." |
| F7 | A bare "dependency" is also tach's and deptry's | fixed: the `external dependency` row's Never adds a package's or a module's dependency |
| F8 | The abbreviations row is neither case of the glossary's header | fixed: the list moved into `.claude/CLAUDE.md`'s Naming bullet; the glossary at 68 rows, spec marked (appendix B) |
| F9 | Block 10 changed two texts the operator can read, which appendix A gives to block 20 | accepted: recorded as block 10's departures, the stack merging whole |
| F10 | `test_migration_0016.py` cites "(coined terms spec)" | fixed: `2026-12-09-coined-terms.md, appendix A, block 20` |
| F11 | Prose lines the lot lengthened past their files' widths | fixed: the 42 lines past 100 columns it added to `architecture.md`, `settings.md`, `operate.md` and the guide, and the workflow's at 144, reflowed; tables left as they are |

## The tests watched failing

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | none, no new behaviour | each test file, paired across renames, keeps its count of `assert` and `pytest.raises` |
| 20 | `test_0016_renames_contact_point_to_server_and_keeps_its_value` (`assert {'contact_point'} == {'server'}`) and `test_the_same_reading_recorded_after_0016_finds_its_variant` (`{..., 'contact_point': '176.103.48.36:4184', ...} != {..., 'server': ...}`), against a `0016` holding its comment only; `test_the_4x_tokens_key_is_one_problem_naming_conditions` (`('tokens', 'Extra inputs are not permitted') != ('tokens', "was renamed 'conditions', ...")`) and `test_the_4x_token_key_of_a_reference_is_one_problem_naming_condition` (`('rules[0].all[0].condition', 'Field required') != ...`), keys renamed without the refusal | the texts: each test's expected text changed first, 10 tests watched failing, then the code |
| 30 | none, documents only | |
| 40 | the three pages' tests against their templates back at "Contact point": `E assert '<th>Server</th>' in '<!doctype html><html lang="en"><head>...'`, three times | then "Server" restored, the three green |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| The operator's `matcher.yml` still says `tokens:` | `test_matcher_config_schema_renamed_keys.py`'s two refusals (block 20) |
| The operator opens a file page | `test_app.py:639`, "Matched conditions:" (block 20); the "Server" header of the file, source and name pages (block 40) |
| The operator reads a source's server in the console | `test_migration_0016.py` (block 20) |
| A job meets a bug at each of its latest iterations | `test_policy.py:286,294`, the alert and its end (block 20) |
| A reader meets one of D1's coined terms | appendix B's fourteen commands, nothing printed at block 40's tip; a term split by a line break the accepted limit |
| A reader opens the glossary | its header and 68 rows (blocks 30, 40) |
| A reader of the workflow meets an adjacent defect | the section "Adjacent defects"; the defect classes command prints nothing (block 30) |
| A spec introduces a name | `agents/reviews/spec.md`, "Reasons and blocks" (block 30) |
| A lot's diff introduces a coined term | `agents/reviews/holistic.md`, item 12 (block 30) |

## What must not change

| Check | Result |
|---|---|
| Each package collects as many tests, but the ones a block names (`-m ''`) | block 10 equal to `main`: amule 235, amule_bump 82, coverage_checks 71, crawler 3232, pytest_settings 4, template_checks 64, vex_checks 131; block 20 crawler 3236, the 4 tests it names; block 30 touches no package; block 40 the same as block 20's tip, a test renamed and none added; its gate crawler 3205 passed, 4 skipped, 27 deselected (3236) |
| Each test file keeps its number of assertions | blocks 10 and 20, paired across renames, `assert` and `pytest.raises` counts equal; block 40 adds three to `test_app.py` (309 to 312, spec marked in section 4), `test_errors.py` keeps its 18 |
| A source variant recorded before the lot is found again | `test_the_same_reading_recorded_after_0016_finds_its_variant` (block 20); `source_content_hash` hashes by position |
| Every metric, route and `crawler.yml` key | untouched by blocks 10, 20 and 40, as their reports state |
| The dated records and the migrations | `git diff --name-only main...HEAD -- agents/specs agents/plans agents/handoffs agents/reference <migrations>` lists the spec, this handoff and `0016_server.sql` (block 40's tip) |

## The lot's counts

- **The fixes made to a lower block**: none, every finding fixed forward in block 40. **Cascaded rebases**: none.
  **Runs re-triggered**: none.
- **Runs**, one `pull_request` run per pull request, each green at its first try, `build-and-verify` on amd64 and arm64
  included (`gh run list --branch <head>`, 2026-12-09): #922 `48337729992`, #923 `48344041910`, #925 `48347403125`;
  block 40's not started, its pull request held.
- **Friction**: block 40 passed the 20-file bound, 24 files and 206 lines against the spec's 3 and 40: the findings
  reach 17 files of code and tests, and F11's reflow four pages of the site. Its teammate stopped before opening the
  pull request, for the operator to decide.
- No body called unreadable so far.

## Pitfalls learned

- **Serena renames run back to back on one line write at stale offsets** (10, 20): five garbled lines in block 10,
  `==SourceServert(` in block 20 after a hand edit on the same line, each caught by `ruff check`. Rename the rightmost
  symbol of a shared line first, and edit a line by hand only after every rename that touches it.
- **Serena follows no dataclass keyword** (10, 40): `has_useful_point=`, `source_namings=`, `function=`, `work=`,
  `unrun_statements=`; it also missed `.work` reads in six files, and a dataclass field's rename leaves a local of the
  same name.
- **pyrefly's renames miss an attribute read after a narrowing** (20), most cross-file attribute reads in the tests
  (`config.tokens`, `explanation.tokens_matched`), and every reference in
  `test_sqlite_source_observation_store_writer.py`: mypy strict is what proves a rename done.
- **A rename reaches the dated scripts of `agents/reference/`** (10): `test_lot4_extra.py`, restored.
- **A rename by text reaches a word holding the old one** (F1): `run_state` inside `unrun_statements` gave
  `unshutdown_requestments`, which the gate, mypy and the run state command, looking for the term at a word's start,
  all pass. After a text rename, `git grep` the new name inside a longer word.
- **A mechanical rename takes a homonym along** (F4): the event loop's turn became an iteration with a job's.
- **An exclusion broader than its phrase hides the term it guards** (10, F2): `ce point` matched inside every "source
  point", `turns? (...|on|...)` "turn once" and "turns on the virtual-time loop", "next turn tries" a job's turn. Probe
  each command with a line it must print before trusting its silence.
- **A line-based grep never sees a term split by a line break** (F2): "download / loop", "run / state", "source /
  rules"; the holistic review found them by joining each paragraph's lines.
- **An exclusion naming the text it excludes goes stale with the rename** (10, 20): the judge command's "Each work
  judged" no longer matched the line block 10 renamed.
- **The migration guide speaks to a 4.x node** (F3): a step for a surface 4.1.0 never had, `source_variants` or the
  source pages, misleads; read the surface at `v4.1.0` before writing its step.

## Not validated

- **`0016` on a real catalog**: run only on the tests' catalogs; the one real catalog is the deployed node's, stopped
  until v5.
- **The Docker integration suites locally**: deselected by the gate, run by continuous integration on each pull request,
  green on #923 (`compose_integration` 20 passed, 1 skipped; the api, download and orchestration suites 6 passed,
  `test_crawler_loop.py`'s new line among them).
- **A node running the lot**: the deployed node stays stopped until v5.
- **The reviews' new item**: first exercised by the next lot's spec review.

## `BACKLOG.md`

Block 30 deleted "An inventory of the coined terms" (Debt), which this lot ships, and entered "A JSON Schema of
`crawler.yml` and `matcher.yml`" (Features), the operator's of 2026-12-09. Block 40 reconciled the file against the
spec's section 6: no other change, each adjacent item keeping its text (stage 5's entry already says
`SourceObservation` and server), and no finding exits to the backlog.

## Next step

The operator decides on block 40, past the 20-file bound, then reads the stack and merges it with
`gh stack merge --rebase`, the lead first rebasing it onto `main` if it moved. The lot changes what the image ships
and two surfaces v5 may break, `matcher.yml`'s keys and the catalog's column; a release is the operator's decision,
v5 planned after lots 5 to 7. The backlog's next lot is v5's lot 5, the webui, which starts from block 10's view
models and block 20's sources' server.
