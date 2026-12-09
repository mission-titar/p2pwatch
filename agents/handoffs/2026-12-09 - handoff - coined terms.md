# Handoff: the coined terms replaced by plain words (tier Spec)

Drafted by block 30's teammate from the block reports (#922, #923, the collapsed "Block report" of each pull request
body) and its own, for the closing block (40) to correct with the holistic review
(`.reviews/coined-terms-holistic.md`). Spec: `agents/specs/2026-12-09-coined-terms.md`, decisions D1 to D8, shipping
`BACKLOG.md`'s "An inventory of the coined terms" (Debt), entered by
`agents/specs/2026-12-07-composition-composers-and-connection-scopes.md` section 6. It replaces lot 4b's rename of the
matcher's `Condition` to `TokenExpression`, the glossary's scope, the spec review's glossary line per concept and the
workflow's defect classes (section 6, "Decisions replaced"). The lot's base is `main` at `0732fde3`.

## Current state

- **Every coined term of D1 gives way to a plain word** in the code, the living documents and the operator's site
  (blocks 10, 20): `SourceObservation`, `SourceServer`, `FileEvaluator.evaluate`, `SourceUnderName`, dependency,
  `ConditionExpression` and condition, `Job` and iteration, `WatchedActivity`, circle, `ShutdownRequestReader` and
  `ShutdownRequestWriter`, code rule, `<Thing>ViewModel`, decision. `DownloadVerdict` keeps its word (section 6).
- **Appendix B's commands at block 30's tip** print nothing but five lines over four commands, each a use the spec
  keeps that the command's exclusions miss (to mark in the spec): source point 1
  (`docs/migration-4x.md:179`, the guide quoting the old « Contact point » column, the command not leaving the guide
  out); file judge 1 (`test_supervisor.py:614`, the supervisor's plain judging, the exclusion still reading "Each work
  judged"); part 2 (`docs/contributing/architecture.md:673,925`, the French verb « part au », « part par » at a line's
  end, which the exclusion's trailing space misses); source rule 1 (`test_argparse_command_line.py:237`,
  `"source-claims"`, a former subcommand the test asserts gone). Every other command prints nothing, the defect
  classes command included.
- **What the operator sees changed in one block** (D4, block 20), each change with its step in `docs/migration-4x.md`:
  `matcher.yml` says `conditions:` and `{ condition: <name> }`, the old keys refused through `renamed_key`, each refusal
  naming the new key; the matcher's refusals say condition, their key paths `conditions.<name>`; catalog migration
  `0016` renames `source_variants.contact_point` to `server` with no copy before it, every `content_hash` unchanged; the
  file, source and name pages say "Matched conditions" and "Server"; the log and the operations alerts say evaluated,
  decision(s), job and iteration, `/health` and the Node page following the bugs alert's message.
- **The glossary holds 69 rows** (appendix B's command; 110 at the base, block 30): its header lets a word in when a
  reader would misread it without its row, one meaning among several or a coined term kept, a class name calling for
  none; the 37 rows restating a class or constant name went, `condition expression` merged into `condition`, the five
  renamed rows that only restated their class went, and `variant` and `Kad word` gained theirs (D3, D7).
- **`.claude/CLAUDE.md`'s Naming refuses a coined term** (D8, block 30), and both reviews check every new name against
  it: the spec review's item no longer asks a glossary row per concept, the holistic review's item 12 reports a coined
  term the diff introduces.
- **The workflow names an adjacent defect after what happens to it** (D6, block 30): fixed in place, asked, or
  backlogged, in the section "Adjacent defects"; a fix-back is "a fix made to a lower block"; the Vocabulary keeps
  tier alone.

## Accepted limits

The spec's section 6 (the operator's choices, 2026-12-09):

- The dated records (`agents/specs`, `agents/plans`, `agents/handoffs`, `agents/reference`) and the migrations up to
  `0015` keep the old terms.
- The download policy's answer stays a `DownloadVerdict`, no decision of the matcher's.
- No automated check sees a new coined term: the two reviews do (D8), as the operator chose over a gate's list.
- A merge refuses a source catalog at `0015`, as for every migration, until a node of this lot has opened it.
- A 4.1.0 `matcher.yml` refused for its `tokens` key shows its other refusals under that key on a second run, once the
  key is renamed; the guide says to run `validate-config` again.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #922 | `refactor/coined-terms-renamed` | every rename but server and condition, no text the operator reads; the spec; past both bounds, approved on its row | 3 179, 196 (2 130, 285 at most) |
| 20 | #923 | `refactor/what-the-operator-sees` | server and condition, with the catalog's column and `matcher.yml`'s keys; the log's and the notifications' texts; past both bounds, approved on its row | 867, 80 (700, 70 at most) |
| 30 | to fill | `docs/glossary-entry-rule` | the workflow's adjacent defects, the glossary cut down, the Naming rule, the reviews, the backlog; this draft | 96, 6 (97, 6) |
| 40 | to fill | `docs/coined-terms-wrap` | closing block | to fill (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5. The lot at block 30's tip: 235 files, +3 665 / -3 156 outside `agents/`
  (`git diff --shortstat main...HEAD -- . ':!agents'`, 2026-12-09).
- **Departures, per block** (each as its report states it):
  - **10**: over the estimate, docstrings and comments reflowed under 100 columns once the longer words landed, and
    the import blocks `poe fix` re-sorted. The periods' SQL CTE `points` became `window_observations`, since one named
    `source_observations` would shadow its own table; `test_combinators`' constant matcher holds a `result`, a boolean
    match rather than a decision; vex_checks' `ClaimProblem` messages say "code rule" (CI output, not the operator's);
    the glossary's `fake` row says "a double that behaves as its port promises", the command flagging "works"; the
    site's Kad and port-sync « tour de sondage » became « sondage »; eight test names shortened to stay under 100
    columns, three reworded where the mechanical word read wrong (`..._before_it_is_recorded`,
    `..._makes_its_dependency_fail`, `..._hold_the_size_and_latest_seen_texts`).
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

## The holistic review's findings, and their exits

To fill by the closing block.

## The tests watched failing

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | none, no new behaviour | each test file, paired across renames, keeps its count of `assert` and `pytest.raises` |
| 20 | `test_0016_renames_contact_point_to_server_and_keeps_its_value` (`assert {'contact_point'} == {'server'}`) and `test_the_same_reading_recorded_after_0016_finds_its_variant` (`{..., 'contact_point': '176.103.48.36:4184', ...} != {..., 'server': ...}`), against a `0016` holding its comment only; `test_the_4x_tokens_key_is_one_problem_naming_conditions` (`('tokens', 'Extra inputs are not permitted') != ('tokens', "was renamed 'conditions', ...")`) and `test_the_4x_token_key_of_a_reference_is_one_problem_naming_condition` (`('rules[0].all[0].condition', 'Field required') != ...`), keys renamed without the refusal | the texts: each test's expected text changed first, 10 tests watched failing, then the code |
| 30 | none, documents only | |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| The operator's `matcher.yml` still says `tokens:` | `test_matcher_config_schema_renamed_keys.py`'s two refusals (block 20) |
| The operator opens a file page | `test_app.py:639`, "Matched conditions:" (block 20); the "Server" header is in the three templates, which no test reads, as none read "Contact point" on `main` |
| The operator reads a source's server in the console | `test_migration_0016.py` (block 20) |
| A job meets a bug at each of its latest iterations | `test_policy.py:286,294`, the alert and its end (block 20) |
| A reader meets one of D1's coined terms | appendix B's commands, the five kept lines above (block 30's tip) |
| A reader opens the glossary | its header and 69 rows (block 30) |
| A reader of the workflow meets an adjacent defect | the section "Adjacent defects"; the defect classes command prints nothing (block 30) |
| A spec introduces a name | `agents/reviews/spec.md`, "Reasons and blocks" (block 30) |
| A lot's diff introduces a coined term | `agents/reviews/holistic.md`, item 12 (block 30) |

## What must not change

| Check | Result |
|---|---|
| Each package collects as many tests, but the ones a block names (`-m ''`) | block 10 equal to `main`: amule 235, amule_bump 82, coverage_checks 71, crawler 3232, pytest_settings 4, template_checks 64, vex_checks 131; block 20 crawler 3236, the 4 tests it names; block 30 touches no package (`git diff --stat` empty), its gate crawler 3205 passed, 4 skipped, 27 deselected (3236), the other packages as block 10's |
| Each test file keeps its number of assertions | blocks 10 and 20, paired across renames, `assert` and `pytest.raises` counts equal |
| A source variant recorded before the lot is found again | `test_the_same_reading_recorded_after_0016_finds_its_variant` (block 20); `source_content_hash` hashes by position |
| Every metric, route and `crawler.yml` key | untouched by blocks 10 and 20, as their reports state |
| The dated records and the migrations | `git diff --name-only main...HEAD -- agents/specs agents/plans agents/handoffs agents/reference <migrations>` lists the spec, this handoff and `0016_server.sql` |

## The lot's counts

To fill by the closing block: the fixes made to a lower block, the cascaded rebases, the runs re-triggered, and any
body the operator called unreadable. Runs at the time of writing (`gh run list --branch <head>`, 2026-12-09): #922
`48337729992` green; #923 `48344041910` in progress.

## Pitfalls learned

- **Serena renames run back to back on one line write at stale offsets** (10, 20): five garbled lines in block 10,
  `==SourceServert(` in block 20 after a hand edit on the same line, each caught by `ruff check`. Rename the rightmost
  symbol of a shared line first, and edit a line by hand only after every rename that touches it.
- **Serena follows no dataclass keyword** (10): `has_useful_point=`, `source_namings=`, `function=`, `work=`; it also
  missed `.work` reads in six files.
- **pyrefly's renames miss an attribute read after a narrowing** (20), most cross-file attribute reads in the tests
  (`config.tokens`, `explanation.tokens_matched`), and every reference in
  `test_sqlite_source_observation_store_writer.py`: mypy strict is what proves a rename done.
- **A rename reaches the dated scripts of `agents/reference/`** (10): `test_lot4_extra.py`, restored.
- **Appendix B's source point command drops every "source point" line** (10), through its `ce point` exclusion, which
  matches inside "source point": checked instead with `git grep -niE 'source[ _-]?points?'`.
- **An exclusion naming the text it excludes goes stale with the rename** (10, 20): the judge command's "Each work
  judged" no longer matches the line block 10 renamed.

## Not validated

- **The Docker integration suites**, `test_crawler_loop.py`'s new line included (block 20), deselected by the gate;
  continuous integration runs them on each pull request.
- **`0016` on a real catalog** (block 20).
- **A node running the lot**: the deployed node stays stopped until v5.
- **The reviews' new item**: first exercised by the next lot's spec review.

## `BACKLOG.md`

Block 30 deleted "An inventory of the coined terms" (Debt), which this lot ships, and entered "A JSON Schema of
`crawler.yml` and `matcher.yml`" (Features), the operator's of 2026-12-09. The closing block reconciles the file against
the spec's section 6 (to fill).

## Next step

The operator reads the stack and merges it with `gh stack merge --rebase`, the lead first rebasing it onto `main` if
it moved. The lot changes what the image ships and two surfaces v5 may break, `matcher.yml`'s keys and the catalog's
column; a release is the operator's decision, v5 planned after lots 5 to 7. The backlog's next lot is v5's lot 5, the
webui, which starts from block 10's view models and block 20's sources' server.
