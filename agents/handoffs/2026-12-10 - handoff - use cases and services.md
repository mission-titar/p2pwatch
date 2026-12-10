# Handoff: the driving ports named as use cases, their implementations as services (tier Spec)

Drafted by block 30's teammate from the block reports (#938, #939, the collapsed "Block report" of each pull request
body) and its own, for the closing block (40) to correct with the holistic review's findings and their exits, the
lot's counts, the current state and the next step.
Spec: `agents/specs/2026-12-10-use-cases-and-services.md`, decisions D1 to D5, shipping `BACKLOG.md`'s "The driving
ports' and the use cases' names" (Must be done before the next release), entered by section 6 of
`agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`. It replaces the decisions its section 6 lists: "Names" in
`agents/specs/2026-10-18-hexagonal-foundations.md` for a driving port, D7 of
`agents/specs/2026-10-18-hexagonal-architecture.md` (every use case is a driving port), the glossary's `use case` row,
its bar on `service` and its `notification service` row, and D4's examples in
`agents/specs/2026-10-20-five-hexagons.md`. The lot's base is `main` at `a95a2e50`.

## Current state

- **The stack is open**: #938, #939, block 30's pull request and the closing block's to come. Runs
  (`gh run list --branch <head>`, 2026-12-10): #938 `48628482049` green at `e7263687`; #939 `48632634088` in progress
  at `2a1bf3ae` when this draft was written; block 30's started at its push.
- **Each of the 23 driving ports is a use case, `<Verb><Thing>UseCase`, in `ports/driving/<verb_thing>_use_case.py`,
  and its implementation a service, `<Verb><Thing>Service`, in `application/services/<verb_thing>_service.py`** (D1,
  block 20). `application/use_cases/` is gone from the six packages, `paging.py` moved under its name, tach's layer
  `use_cases` renamed `services`. The tests mirror it (`tests/application/services/test_<verb_thing>_service.py`); the
  fakes are `tests/fakes/application/services/fake_<verb_thing>_use_case.py`, `Fake<Verb><Thing>UseCase`. The
  response models keep their names, in their port's module.
- **A name holding a use case follows its type** (D3, block 20): typed by the port in a driving adapter,
  `merge_catalogs_use_case` (the command lines, `WebuiReads`' fields); typed by the service in a composition,
  `<verb_thing>_service` (`ProcessComposer.request_shutdown_service`, `ReadingComposer.run_console_query_service`,
  `amule_bump`'s `build_bump_amule_service`).
- **`merge`'s logger is `p2pwatch.application.services.merge_catalogs_service`** (section 2, block 20), the one name an
  operator sees change; `tests/composition/test_main.py` asserts it.
- **Where a notification goes is a `NotificationDestination`** (D4, block 10): `Notifier.destinations()`,
  `notify(destination, *, notification)`, `PendingNotification.destination`,
  `SendsFailedAlert.notification_destination`, `ObservabilityPlan.skipped_destination`. Its config entry is a
  `NotificationDestinationConfig` and the apprise notifier is built on `AppriseDestinations` (the two adjacent fixes,
  below). The dependency's name (`notifier discord community`) and the refusal's "the service refused it" stay.
- **The glossary** (D2, blocks 10 and 20): `use case` names the driving port (`ValidateConfigUseCase`), never
  `interactor`; `service` its implementation (`ValidateConfigService`), never a step or a notification destination;
  the `notification destination` row replaces `notification service`; `step`, `circle`, `driving`, `response model`,
  `external dependency` and `notification` follow. `.claude/CLAUDE.md`'s hexagonal rule names `services/`.
- **The gate holds both suffixes** (D5, block 30): four ast-grep rules run by `code-pattern-check`, two messages, one
  per suffix ("A class ends with `UseCase` exactly when it is a driving port, an abstract class of
  `application/ports/driving/`", "A class ends with `Service` exactly when it is a class of `application/services/`, a
  use case's implementation"):

| Rule | Scope (`files`, `ignores`) | Refuses |
|---|---|---|
| `driving-port-names` | `packages/*/src/*/application/ports/driving/**/*.py` | a class whose bases hold `ABC` (or `abc.ABC`) not ending with `UseCase`, or one ending with `UseCase` without it |
| `no-use-case-outside-driving-ports` | `packages/*/src/**/*.py` but `ports/driving/**` | a class ending with `UseCase` |
| `service-names` | `packages/*/src/*/application/services/**/*.py` | a class not ending with `Service` |
| `no-service-outside-services` | `packages/*/src/**/*.py` but `services/**` | a class ending with `Service` |

- **The contributors' architecture page** (`docs/contributing/architecture.md`): section 4's hexagons' table names the
  use cases, its paragraph on `application/` defines use case and service (block 20) and names the rule (block 30);
  section 10 says destination (block 10).

## Accepted limits

The spec's section 6 (the operator, 2026-12-10):

- The driven ports keep their names; their implementation carries its system's name.
- "Service" keeps its plain meaning in prose, in the tests' identifiers of a compose or s6 service and in the operator's
  texts ("the service refused it"); the rule reads class names only.
- The rule reads a class's name and folder, not which use case a service implements.
- Inside a driving adapter, the call to a use case stops on its abstract method.
- The dated records keep the old names, and so does local.db's applied migration `0017` in its comment.

## What was built, block by block

| # | PR | Branch | Block | Lines, files (estimated) |
|---|---|---|---|---|
| 10 | #938 | `refactor/notification-destination` | `NotificationService` renamed, the spec, two adjacent renames | 525, 35 (375, 34) |
| 20 | #939 | `refactor/use-cases-and-services` | the 23 ports and services renamed, `services/`, the fakes, the parameters, the glossary, the architecture page | 1104, 155 (950, 155) |
| 30 | (block 30's) | `chore/use-case-and-service-names-rule` | the gate's four rules and their tests, `code-pattern-check`'s help, the architecture page's sentence | 112, 10 (120, 7) |
| 40 | (closing) | `docs/use-cases-and-services-wrap` | closing block: the holistic findings, `BACKLOG.md`, this handoff | (40, 3) |

- **Each measured by the workflow's commands against its parent branch**, as its report states; the estimates are the
  spec's section 5.
- **Past the bounds**: block 10, 35 files by its row's waiver, and 525 lines, past the line bound its row did not
  waive: the rename alone measured 497 once 11 docstrings were reworded at constant length, the two adjacent fixes
  adding 17 and 15 lines. Block 20, 1104 lines and 155 files, by its row's waiver of both; git detects each of its 110
  moves as a rename.
- **Adjacent defects, block 10**, each asked by the lead and approved by the operator ("ok", "Ok"), each its own
  commit: `NotificationTarget` (`domain/crawler_config.py`) became `NotificationDestinationConfig`, as the other config
  classes (`DownloadConfig`), 9 references in 4 files, no config key changed; `AppriseTargets` became
  `AppriseDestinations` and `AppriseNotifier.__init__`'s `targets` parameter `destinations`, "target" being the
  project's word for an episode segment.
- **Departures, per block** (each as its report states it):
  - **10**: `architecture.md` says destination beyond the lines naming the class, in the other sentences of the same
    passages (sections 10 to 10.3), so that none says both. Four test names shortened once past 100 columns, as
    appendix A foresaw.
  - **20**: D3 applied past appendix B's checks: `test_app.py`'s constants (`_NO_FILE_LISTER` becomes
    `_NO_LIST_FILES_USE_CASE`, and seven others), the service tests' locals (`describe_file_service`, ...),
    `_child_request_shutdown_service`, `_Controls.request_shutdown_use_case`; the docstrings naming a port by its agent
    noun now say the use case or the service. Kept: `test_boot_container_service.py`'s harness class `Booter`, the
    locals `checker` and `description`, `run_console_query` (a bound method), the `as Booter` alias of
    `no-driving-port-in-composition-test.yml`. `application-imports.yml`'s message says "Outside its ports, the
    application imports...", where it said "A use case". `tach.toml`'s renamed modules keep their place. Two paragraphs
    of `architecture.md` keep lines of 103 and 105 characters rather than rewrap.
  - **30**: four rules, one per scope, ast-grep reading no path in a rule's body; `docs/contributing/architecture.md`
    names the rule in one sentence, which appendix A does not list (as the previous lot's block 50 did for its own);
    the rules' tests write their invalid cases with names no block renamed (`SourceRanker`, `FileCounter`,
    `RankSources`, `WebhookService`), since an old name there makes appendix B's names-gone checks print it.

## The tests watched failing

| Block | Red steps, against | Notes |
|---|---|---|
| 10 | none: a rename, no behaviour changed (appendix A) | |
| 20 | none: the same | |
| 30 | the rules' 12 invalid cases against four stub rules matching nothing (`kind: class_definition`, `regex: ^$`): `[Missing] Expect rule driving-port-names to report issues, but none found in: ...`, `FAIL driving-port-names  ....MMMMM`, `FAIL no-use-case-outside-driving-ports  ...MM`, `FAIL service-names  ...MMM`, `FAIL no-service-outside-services  ...MM`, `test failed. 22 passed; 4 failed;` | re-run on a scratch copy after the invalid cases' renaming, the same 12; green with the rules, 26 passed |

## Section 4's rows, where each is held

| Row | Held by |
|---|---|
| A reader meets a driving port | block 20; `driving-port-names` and `service-names` since block 30. At block 30's tip (2026-12-10): `git grep -h -o '^class [A-Za-z]*(ABC)' -- 'packages/*/src/*/application/ports/driving/*.py'` 23 lines, each `UseCase(ABC)`; under `services/` 23 classes, each `...Service` |
| A reader of `main` meets a use case being built | block 20, `MergeCatalogsService(...)`; appendix B's `$IMPLEMENTATIONS` 190 to 0 |
| A driving adapter's parameter holding a use case | block 20; `$SNAKE` 574 to 0, `$PORTS` 352 to 0 |
| A reader follows a notification | block 10; `NotificationService\|notification_service` 140 to 0, `notify(service` 6 to 0 |
| "Use case" or "service" in the glossary | block 20: the rows hold `ValidateConfigUseCase` and `ValidateConfigService`; `grep -c use_cases .claude/rules/glossary.md` 2 to 0 |
| A new driving port not ending with `UseCase` | `driving-port-names` (block 30): its test; the probe below |
| A new class under `services/` not ending with `Service` | `service-names` (block 30): the same |
| A class ending with `UseCase` or `Service` elsewhere | `driving-port-names` (no `ABC`), `no-use-case-outside-driving-ports`, `no-service-outside-services` (block 30): the same |

- **The probe of the rules' folders** (block 30; `ast-grep test` ignores `files:`): `git archive` of block 20's tip
  `2a1bf3ae` in the scratchpad, six classes added: `Foo(ABC)` and the dataclass `QuxUseCase` under the crawler's
  `ports/driving/`, `Bar` under `vex_checks`' `services/`, `BazService` under `p2pwatch_amule`'s `domain/`,
  `QuuxUseCase(ABC)` under the crawler's `domain/`, and in `ports/driving/nested/deep.py` a `DeepUseCase(ABC)` and a
  `Deep(ABC)`. `ast-grep scan` with block 20's rules: exit 0, nothing printed (today the four pass). With the four
  rules added: exit 1, six errors, `no-service-outside-services` `baz_service.py:1:1`, `service-names` `bar.py:1:1`,
  `no-use-case-outside-driving-ports` `quux_use_case.py:4:1`, `driving-port-names` `foo.py:4:1`,
  `qux_use_case.py:5:1` and `nested/deep.py:8:1`; `DeepUseCase` passes, the nested folder inside both the scope and
  the ignore. On the real tree the scan finds nothing, the 22 `Fake<Verb><Thing>UseCase` of
  `tests/fakes/application/services/` outside every scope.

## What must not change

| Check | Result |
|---|---|
| Tests collected (`uv run pytest --collect-only -q -m ''`) | amule 237, amule_bump 83, coverage_checks 72, crawler 3237, pytest_settings 4, template_checks 66, vex_checks 136: at the base `a95a2e50` (measured by block 10 before any edit) and at the tips of blocks 10, 20 and 30. Block 10: ids identical in six packages, the crawler's paired one to one by rename (42 ids) |
| Assertions (`ast` count of `assert` and `pytest.raises` per test file, paired by rename) | equal in all 620 test files at block 10's tip and at block 20's (4339, 0 mismatches, 57 renamed files paired); block 30 touches no Python |
| The operator's surfaces | `git diff origin/main...HEAD -- docs ':!docs/contributing' deploy` prints nothing at block 30's tip (2026-12-10). Block 10: the changed f-strings print the same (`notification sending {destination}`, `notifier {destination}`, the alerts' messages). Block 20: an `ast` comparison of every changed Python file's non-docstring string constants, paired by rename, finds one change, `test_main.py`'s asserted logger name |
| The driven ports, the steps, the response models | at block 30's tip: no rename under `ports/driven` or `steps` against `origin/main`; 23 response models in `ports/driving/`, unchanged (block 20) |

## The lot's counts

- **Fixes made to a lower block: none so far. Cascaded rebases: none.** Block 10's two adjacent fixes were committed
  on its own branch before block 20's was cut from it (`git reflog`, 20:27 and 20:28 on 2026-12-10).
- **Runs** (2026-12-10): #938 two, `48616316179` at `0b043fa4` and `48628482049` at `e7263687` after its adjacent
  fixes, both green; #939 one, `48632634088`, in progress at this draft; block 30's started at its push.
- No body called unreadable so far: the operator has not read the stack yet.

## Pitfalls learned

- **Serena's rename (pyrefly) follows no keyword of a `kw_only` dataclass's constructor** (10, 20):
  `PendingNotification(service=...)`, `SendsFailedAlert(notification_service=...)`; renaming `WebuiReads`'
  `crawl_summarizer` renamed its declaration only, neither `self._reads.crawl_summarizer` nor the constructors'
  keywords. A parameter or a `self._x` attribute is no symbol for Serena. Each was renamed by a scoped, word-bounded
  text pass, then checked by mypy strict and pyrefly.
- **Serena's `rename_symbol` reported success and left the class's own definition unrenamed** (20), twice
  (`FileLister`, `RunConsoleQuery`), every reference renamed: a `git grep -w` of the old name after each rename caught
  both.
- **A Serena rename reached a dated instrument** (20): `agents/reference/2026-11-09-v5-lot4-instruments/test_lot4_extra.py`,
  restored as it was.
- **`git mv` of a package folder leaves its gitignored `__pycache__`** (20), the emptied `use_cases/` then an
  importable namespace package: removed by hand.
- **A rename lengthens a docstring's first line past 100 columns, which `ruff format` leaves** (20): `E501` on 8
  docstrings, rewrapped by hand.
- **A small test file is not paired with its new name** (10): `test_notification_service.py` to
  `test_notification_destination.py`, too unlike for git's rename detection, counts as a deletion and an addition.
- **Appendix B's second command of block 10 prints 67 lines once block 20 lands** (30): `-w 'services'` matches the new
  module paths `application.services` and `application/services`, and nothing else
  (`| grep -v -E 'application[./]services'` leaves no line at block 30's tip, 2026-12-10). The holistic review re-runs
  it with that filter.
- **A rule test's invalid case written with an old name makes appendix B's names-gone checks print it** (30): the
  first draft's `CatalogMerger`, `FileLister`, `MergeCatalogs` and `NotificationService`, renamed before the push.
- **`ast-grep test` ignores a rule's `files:` and `ignores:`** (30): only a scan on a copy of the tree proves them. A
  glob `<folder>/**/*.py` matches the folder's own files as well as its subfolders' (the probe).

## Not validated

- **The Docker integration suites** were not run locally (blocks 10, 20; their modules pass mypy strict and pyrefly);
  continuous integration runs them on each pull request. Block 30 changes no Python.
- **A node running the lot**: the deployed node stays stopped until v5.
- **A port written with `metaclass=ABCMeta`** (30): the rules read `ABC` or `abc.ABC` among a class's bases, the one
  form `src` writes (`git grep ABCMeta -- packages` prints nothing, 2026-12-10); such a port named `...UseCase` would be
  refused, one named otherwise would pass.

## `BACKLOG.md`

The lot ships "The driving ports' and the use cases' names" (Must be done before the next release): the closing block
deletes it (c). Blocks 10 to 30 add no entry; the adjacent items stay open as section 6 says.

## Friction

- **Block 10 past its estimate and past the line bound its row did not waive**: 375 lines and 34 files estimated, 525
  and 35 measured, 497 for the rename alone.
- **Block 20 past its line estimate**: 950 estimated, 1104 measured, within its row's waiver.
- **Block 30 past its file estimate**, within both bounds: 120 lines and 7 files estimated, 112 and 10 measured, four
  rules and four tests where the estimate counted three of each, and the architecture page's sentence.

## Next step

The closing block (40): the holistic review over `git diff origin/main...origin/chore/use-case-and-service-names-rule`,
its findings fixed; section 5's rows of blocks 10 and 30 and appendix B's block 10 command corrected, each with its
`(Corrected: ...)`; the `BACKLOG.md` entry deleted; this handoff corrected. Then the operator reads the stack, #938 to
the closing block's pull request, and merges it with `gh stack merge --rebase`. A release is the operator's decision,
v5 planned after lots 5 to 7; then lot 5 of the v5, the webui, whose new use cases follow D1 under the rules of D5.
