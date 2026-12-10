# The driving ports named as use cases, their implementations as services

Tier Spec, settled with the operator in its Discuss on 2026-12-10. It ships the backlog's "The driving ports' and the
use cases' names" (Must be done before the next release, v5's ordered list), entered by section 6 of
`agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`. The facts are measured at `a95a2e50` (appendix C).

## 1. In short

Each of the 23 driving ports of the six packages is named after the one who does its action (`CatalogMerger`), and
its implementation after its operation (`MergeCatalogs`): nothing tells which one is the interface, and
`MergeCatalogs(finder, ...)` in `main` reads as a call that merges. This lot takes Hombergs' pair: the driving port is
the use case, `MergeCatalogsUseCase`, and its implementation a service, `MergeCatalogsService`, in
`application/services/`. The one class already named a service, `NotificationService`, becomes
`NotificationDestination`, and a gate rule keeps both suffixes in their place.

## 2. What the operator will see

One name: `merge`'s log lines name their logger `p2pwatch.application.services.merge_catalogs_service`, where `main`
says `p2pwatch.application.use_cases.merge_catalogs`, a name no release has shipped (v4.1.0 logged under
`mulewatch.merge`). Every other subcommand, page, log line, notification, alert and metric is unchanged.

## 3. Decisions

- **D1. A driving port is named `<Verb><Thing>UseCase`, its implementation `<Verb><Thing>Service`, in
  `application/services/`, which replaces `application/use_cases/`.** *The suffix tells the interface from its
  implementation and makes both nouns, as in Hombergs' "Get Your Hands Dirty on Clean Architecture"
  (`SendMoneyUseCase`, `SendMoneyService`).* Block 20.
- **D2. "Use case" names the driving port, the operation the core offers, and "service" its implementation; the
  glossary no longer bars `service`.** *The names now carry Hombergs' meaning; the bar, added at lot 1a's close
  (2026-10-18), excluded a synonym and recorded no reason against this pair.* Block 20.
- **D3. Everything named after a driving port takes its new name: its module, its fake, its tests; and a name holding
  a use case follows its type, `merge_catalogs_use_case` typed by the port, `merge_catalogs_service` by the service.**
  *One concept, one name in every layer, as D4 of `agents/specs/2026-10-20-five-hexagons.md` has a parameter name the
  port it receives.* Block 20.
- **D4. `NotificationService` becomes `NotificationDestination`, and the notifier says `destinations()` and
  `notify(destination, ...)`.** *It is where a notification goes, a configured URL named by its scheme and audience,
  and no service in D2's sense; "destination" is plain English and evokes no URL, which carries the webhook's token.*
  Block 10.
- **D5. A gate rule holds the suffixes: a class of `src` ends with `UseCase` exactly when it is an abstract class of
  `ports/driving/`, and with `Service` exactly when it is under `services/`.** *The gate holds a naming convention
  where a reviewer would have to remember it, as it holds the Writers' verbs; and it keeps a second
  `NotificationService` out.* Block 30.

## 4. Acceptance

Each item is a situation, then what happens once the lot is merged; in italics, what happens on `main` today. The
checks that hold them: appendix B.

### Reading the code

- **A reader meets a driving port.** Its name ends with `UseCase`, and its implementation's, under
  `application/services/`, with `Service`. *Today: `CatalogMerger` and `MergeCatalogs`, under
  `application/use_cases/`.*
- **A reader of `main` meets a use case being built.** It reads `MergeCatalogsService(...)`, a class. *Today:
  `MergeCatalogs(...)`, a verb.*
- **A reader meets a driving adapter's parameter holding a use case.** It says which: `merge_catalogs_use_case`.
  *Today: `catalog_merger`, the port's old name.*
- **A reader follows a notification to where it is sent.** It meets `NotificationDestination`, `destinations()` and
  `notify(destination, ...)`. *Today: `NotificationService`, `services()`, `notify(service, ...)`.*
- **A reader looks up "use case" or "service" in the glossary.** The first names the driving port, the second its
  implementation. *Today: "use case" names the implementation, and `service` is a word never said.*

### A new name

- **A new driving port's name does not end with `UseCase`.** The gate fails, naming its rule. *Today: it passes.*
- **A new class under `application/services/` has a name that does not end with `Service`.** The gate fails. *Today:
  the folder does not exist.*
- **A class of `src` that is no driving port has a name ending with `UseCase`, or one outside `services/` a name
  ending with `Service`.** The gate fails. *Today: `NotificationService` passes.*

### What must not change

- Every behaviour the tests check: each package collects as many tests as before, and each test file, under its new
  name, keeps its number of assertions.
- Every surface the operator reads: the subcommands, their arguments, lines and exit codes; the webui's routes and
  pages; the log lines, but the name of `merge`'s logger (section 2); the notifications; the alerts' names
  (`notifier discord community`); the metrics.
- The names of the driven ports, the steps and the response models.

## 5. Blocks

| Block | Branch | Content | Size, estimated |
|---|---|---|---|
| 10 | `refactor/notification-destination` | `NotificationService` renamed; the spec; past the file bound (Corrected: past both bounds, two adjacent renames added, appendix A) | 375 lines, 34 files (Corrected: 525 lines, 35 files) |
| 20 | `refactor/use-cases-and-services` | the 23 driving ports and their implementations renamed, `services/`, the fakes, the parameters, the glossary, the architecture page; past both bounds | 950 lines, 155 files (Corrected: 1104 lines) |
| 30 | `chore/use-case-and-service-names-rule` | the gate rule and its tests | 120 lines, 7 files (Corrected: 112 lines, 10 files: four rules, four tests, `pyproject.toml`, the architecture page) |
| 40 | `docs/use-cases-and-services-wrap` | closing block | 40 lines, 3 files (Corrected: 117 lines, 19 files, the holistic review's seven findings fixed) |

One stack from `main`. Blocks 10 and 20 rename and move, and rewrite only the documents that describe what they
rename (glossary rows, the architecture page, `.claude/CLAUDE.md`) and the one test asserting `merge`'s logger name:
they pass the bounds of `agents/workflow.md` by the operator's choice (2026-12-10), each flagged on its row. Block 10
comes first, so that once block 20 lands no class but a use case's implementation is named a service; block 30 comes
after both, since its rule refuses `NotificationService` and reads `services/`. The estimates are a Sonnet agent's at
`a95a2e50` (`.reviews/driving-names-estimates.md`), the files it missed added by the spec's review, but the closing
block's, the previous lots'; block 20's moves (23 ports, 24 modules, 23 test modules, 22 fakes, and the renamed
folders' empty `__init__.py`) are each detected as a rename.

## 6. Limits and scope

### Accepted limits

- The driven ports keep their names: their implementation already carries its system's name (`SqliteCatalogCopier`
  for `CatalogCopier`), so neither is mistaken for the other, and `.claude/CLAUDE.md`'s Reader/Writer rule names them.
- The word "service" keeps its plain meaning in prose, in the tests' identifiers of a compose or s6 service, and in
  the operator's texts (an outside service such as Discord, "the service refused it"). The rule reads class names
  only (D5).
- The rule reads a class's name and folder, not which use case a service implements: a `MergeCatalogsService`
  implementing `ListFilesUseCase` passes it.
- Inside a driving adapter, the call to a use case still stops on its abstract method, as section 6 of
  `agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md` accepts.
- The dated records (`agents/specs`, `agents/plans`, `agents/handoffs`, `agents/reference`) keep the old names, and so
  does local.db's applied migration `0017` in its comment, since an applied migration is never edited; the table it
  created, with its `service_*` columns, was dropped by `0019`.

### Decisions replaced

- In `agents/specs/2026-10-18-hexagonal-foundations.md`, "Names": "A port is named after the one who does its
  action: `CatalogMerger`" no longer holds for a driving port, and "A use case is named after its operation:
  `ValidateConfig`, `MergeCatalogs`" becomes the port, `ValidateConfigUseCase`, implemented by
  `ValidateConfigService` (D1, D2).
- D7 of `agents/specs/2026-10-18-hexagonal-architecture.md`, "Every use case has a driving port": every use case is a
  driving port, which a service implements (D2). Its reason holds.
- The glossary's `use case` row and its bar on `service` (lot 1a, 2026-10-18) (D2); its `notification service` row
  (D4).
- D4 of `agents/specs/2026-10-20-five-hexagons.md`: its examples (`logic_free_checker`) take the new names; its rule
  holds (D3).

### Adjacent backlog items

- **When a callback typed by a Protocol stays, and when the class it calls replaces it** (Debt): untouched, settled in
  its own Discuss; the lot renames no callback.
- **Lot 5, the webui**: its new use cases follow D1, the rule holding it (D5); the webui's use cases change names in
  block 20.
- **Lot 7, the migration guide and the docs**: the guide's list of v5's logger names omits `merge`'s (v4.1.0's
  `mulewatch.merge`), which this lot sets (section 2), and lot 7 writes the guide against what lots 1 to 6 leave;
  the contributors' architecture page is updated by blocks 10 and 20.
- **A generic way to write the tests' stubs and spies**: the driving ports' fakes are renamed and moved, not changed.
- **Test quality**, **no wait left unarmed in a session**, **lot 6**, **the Grype scan back on p2pwatch**, **multi
  network**, **sort the files view by first seen**, **the webui in the visitor's time zone**, **`merge` refuses a
  source whose schema is not the node's**, **mutation testing in the gate**, **contract tests for the fakes of outside
  systems**, **adopt ty**, **drop the wxWidgets build**: untouched, none names a driving port or a notification
  service.

## Appendix A. Design, block by block

### Block 10, `NotificationDestination` (D4)

- `domain/observability/notification_service.py` becomes `notification_destination.py`, its class
  `NotificationDestination`, its docstrings saying destination.
- The `Notifier` port: `services()` becomes `destinations()`, `notify(service, *, notification)` becomes
  `notify(destination, *, notification)`; `AppriseNotifier`, the notifier's fakes, the outbox, the sender, the
  dispatcher, the crawl composer, the events, `notification_sends.py` and the policy follow: every identifier holding
  one (`service`, `services`, `<x>_service`, `service_dependency`, `ONE_SERVICE_PER_AUDIENCE`) says destination, its
  tests, their names and its fakes included.
- Unchanged, since they name an outside service or an operator's text: the `ExternalDependency` name
  `notifier <destination>` (`notifier discord community`), the refusal's "the service refused it".
- The glossary: the `notification service` row becomes `notification destination`, its "never" a bare `destination`
  outside the notification code (the notifier, its outbox, sender and dispatcher), since a merge's destination is a
  catalog (Corrected: a bare `destination` in the merge's code, the composers' names breaking the list, the holistic
  review's third finding); the rows `external dependency` and `notification` ("what a `Notifier` sends each service
  of an audience") follow.
- The comments that say service for it: `domain/health/external_dependency.py` ("None for the notification
  services"), `tests/composition/test_crawler_composition_wiring.py`, `tests/support/composition/crawl_composer.py`.
- `docs/contributing/`: its lines naming the class or the notifier's methods.
- A test name saying `destination` for `service` is 4 characters longer: ruff then formats the `def` past 100
  columns in at least `test_apprise_notifier.py:133`, `test_notification_sender.py:261`,
  `test_notification_outbox.py:75` and `test_observability_dispatcher.py:221`; each is shortened, its meaning kept.
- (Corrected: two adjacent renames, asked by the lead and approved by the operator during the block:
  `NotificationTarget` became `NotificationDestinationConfig`, as the other config classes, and `AppriseTargets`
  `AppriseDestinations` with its parameter `targets`, "target" being an episode segment; block 40 renamed the latter
  `AppriseDestinationConfigs` and `destination_configs`, the holistic review's fourth finding.)
- **Tests**: renamed with what they test; no behaviour changes, so no red step.
- **Why**: D4; first, so that block 20's services are the only classes named so.

### Block 20, the use cases and their services (D1 to D3)

- Each driving port module `ports/driving/<agent_noun>.py` becomes `ports/driving/<verb_thing>_use_case.py`, its class
  `<Verb><Thing>UseCase` (appendix C, table C1); its response models stay in it, under their names.
- `application/use_cases/` becomes `application/services/` in the six packages (`git mv`), each module
  `<verb_thing>_service.py`, its class `<Verb><Thing>Service`; `paging.py` moves under its name, since its `PAGE_SIZE`
  is shared by four services and `tach.toml` declares the folder as one module.
- The tests mirror it: `tests/application/use_cases/` becomes `tests/application/services/`, each test file named after
  its new module (`test_merge_catalogs_service.py`), which `coverage_checks` requires of a module's own tests.
- The fakes: `tests/fakes/application/use_cases/fake_<agent_noun>.py` becomes
  `tests/fakes/application/services/fake_<verb_thing>_use_case.py`, the class `Fake<Verb><Thing>UseCase`: named after
  the port it implements, kept where the implementation it replaces lives, as `FakeCatalogCopier` is for a driven
  port.
- A parameter, attribute, keyword argument, function or variable named after a driving port takes the snake case of
  its type's new name (D3): typed by the port, `<verb_thing>_use_case` (the command lines' and the webui's
  `catalog_merger` becomes `merge_catalogs_use_case`, `WebuiReads`' fields likewise); typed by the service, which
  `no-driving-port-in-composition` makes of every composition's, `<verb_thing>_service`
  (`ProcessComposer.shutdown_requester` and `ReadingComposer`'s parameter become `request_shutdown_service`,
  `ReadingComposer.console_query_runner` `run_console_query_service`, `amule_bump`'s `build_amule_bumper`
  `build_bump_amule_service`, the tests' variables likewise).
- `merge`'s logger, named by its service's module, becomes `p2pwatch.application.services.merge_catalogs_service`
  (section 2): `tests/composition/test_main.py`'s asserted name changes with it, its comment ("An operator's filters
  keep its module's name") still true.
- `tach.toml`: the modules' paths, the layer `use_cases` renamed `services`, its comment.
- `.claude/CLAUDE.md`: the circles of the hexagonal rule, and the path-scoped table's "the `merge` use case", which
  names the service's module. `.claude/rules/merge.md` and `text-encoding.md`: their paths.
- The glossary: `use case` names the driving port (`ValidateConfigUseCase`), never `interactor`; a new row, `service`,
  its implementation in `application/services/` (`ValidateConfigService`), never a step or a notification
  destination; `step` is never a service; `circle`, `driving` and `response model` follow D2.
- `docs/contributing/architecture.md`: its paths, its names, and its prose where "cas d'usage" named the
  implementation.
- `ast-grep/`: the mentions of `application-imports.yml` and `no-driving-port-in-composition.yml`, the latter's test
  (four lines), and `no-literal-logger-name-test.yml` (`StdlibLogger(MergeCatalogs.__module__)`).
- A name up to ten characters longer can push a line past 100 columns: `uv run poe fix` wraps it. No test name holds an
  old name.
- **Tests**: renamed with what they test; no behaviour changes, so no red step.
- **Why**: D1 to D3.

### Block 30, the gate rule (D5)

- ast-grep rules in `ast-grep/rules/`, scanned by `code-pattern-check`, refusing under `packages/*/src/`:
    - in `application/ports/driving/`, a class whose bases include `ABC` and whose name does not end with `UseCase`;
    - a class whose name ends with `UseCase` and that is no such class (outside that folder, or without `ABC`);
    - in `application/services/`, a class whose name does not end with `Service`;
    - outside that folder, a class whose name ends with `Service`.
- Each with its test in `ast-grep/tests/`, written first, a valid and an invalid case per part; the red step runs on
  a stub rule matching nothing, since a test naming no rule is an error, not a failed assertion (pitfall of
  `agents/handoffs/2026-12-09 - handoff - main runs the chosen subcommand.md`).
- `pyproject.toml`: `code-pattern-check`'s help names the new check.
- (Corrected: `docs/contributing/architecture.md` states the rule in one sentence, beside its definition of a use
  case and a service.)
- **Why**: D5.

### Block 40, the closing block

The holistic review's findings fixed, `BACKLOG.md` reconciled (the entry deleted), the handoff.

## Appendix B. Acceptance, in detail

- **The names gone**: from the repository's root, each command prints nothing once its block is merged, so any line
  it prints fails the block; today each prints the count in its comment, the dated records left out. `$PORTS`,
  `$IMPLEMENTATIONS` and `$SNAKE` are appendix C1's three old-name columns joined with `|`, the third in snake case
  (`catalog_merger`). `$PORTS` and `$SNAKE` are read without `-w`, so a fake's class or a compound name
  (`FakeCatalogMerger`, `_shutdown_requester`) counts; no new name contains an old one. `$IMPLEMENTATIONS` keeps it,
  since `MergeCatalogsService` holds `MergeCatalogs`.

```bash
W=(packages docs/contributing .claude ast-grep tach.toml pyproject.toml)
# Block 10
git grep -o -w -E 'NotificationService|notification_service' -- "${W[@]}"  # today 140
git grep -n -w -E 'services|ONE_SERVICE_PER_AUDIENCE|skipped_service|\w*service_dependenc\w*|configured_services' -- packages/crawler/src packages/crawler/tests ':!packages/crawler/tests/integration' | grep -v 'compose\["services"\]'  # today 142 lines
git grep -n 'notify(service' -- packages                                     # today 6
# Block 20
git grep -o -E "$PORTS" -- "${W[@]}"               # today 352
git grep -o -w -E "$IMPLEMENTATIONS" -- "${W[@]}"  # today 190
git grep -o -E "$SNAKE" -- "${W[@]}"               # today 574
git ls-files 'packages/*/src/*/application/use_cases/**' 'packages/*/tests/**/use_cases/**'  # today 87 files
grep -c use_cases .claude/rules/glossary.md                                    # today 2
```

- (Corrected: once block 20 lands, block 10's second command prints the new module paths `application.services`
  and `application/services`, which `| grep -v -E 'application[./]services'` drops; and it leaves out
  `tests/integration`, where the fault stack's test still said service, the holistic review's second finding.)

- **The new names**: `git grep -h -o '^class [A-Za-z]*(ABC)' -- 'packages/*/src/*/application/ports/driving/*.py'`
  prints 23 lines, each ending with `UseCase(ABC)` (today none), and
  `git grep -h -o '^class [A-Za-z]*' -- 'packages/*/src/*/application/services/*.py'` 23 lines, each ending with
  `Service` (today no such folder). The glossary's rows `use case` and `service` hold `ValidateConfigUseCase` and
  `ValidateConfigService`.
- **The names kept**: `git diff -M --name-status --diff-filter=R origin/main...HEAD --
  'packages/*/src/*/application/ports/driven' 'packages/*/src/*/application/steps'` prints nothing, and
  `git grep -h -o -E '^class [A-Za-z]+:' -- 'packages/*/src/*/application/ports/driving/*.py' | sort` prints the same 23
  response models before and after.
- **A new name**: each rule's test holds a valid and an invalid case per part; and on a scratch copy of the tree, a
  class `Foo(ABC)` added under `ports/driving/`, a dataclass `QuxUseCase` there, a class `Bar` under `services/` and a
  class `BazService` under `domain/` each fail `ast-grep scan` with its rule's id. Today the four pass.
- **The tests unchanged**: each package's `uv run pytest --collect-only -q -m ''` count, measured by block 10 at its
  base and again at each block's tip; each test file's count of `assert` statements and `pytest.raises` calls (the
  `ast` count of appendix B of `agents/specs/2026-12-08-no-nested-definitions.md`), paired by rename.
- **The operator's surfaces unchanged**: `git diff origin/main...HEAD -- docs ':!docs/contributing' deploy` prints
  nothing; and every string literal the diff changes is a docstring, an f-string whose output is the same, or
  `test_main.py`'s asserted logger name (the holistic review reads them, and the bare `service`s, whose plain meaning
  stays).

## Appendix C. Facts

### C1. The 23 driving ports, at `a95a2e50`

Each port has one abstract method and one implementation.

| Package | Port | Implementation | Use case (port) | Service |
|---|---|---|---|---|
| `amule_bump` | `AmuleBumper` | `BumpAmule` | `BumpAmuleUseCase` | `BumpAmuleService` |
| `amule` | `ApiHealthChecker` | `CheckApiHealth` | `CheckApiHealthUseCase` | `CheckApiHealthService` |
| `amule` | `ContainerBooter` | `BootContainer` | `BootContainerUseCase` | `BootContainerService` |
| `coverage_checks` | `UnitCoverageChecker` | `CheckUnitCoverage` | `CheckUnitCoverageUseCase` | `CheckUnitCoverageService` |
| `crawler` | `CatalogMerger` | `MergeCatalogs` | `MergeCatalogsUseCase` | `MergeCatalogsService` |
| `crawler` | `ConfigValidator` | `ValidateConfig` | `ValidateConfigUseCase` | `ValidateConfigService` |
| `crawler` | `ConsoleQueryRunner` | `RunConsoleQuery` | `RunConsoleQueryUseCase` | `RunConsoleQueryService` |
| `crawler` | `CrawlSummarizer` | `SummarizeCrawl` | `SummarizeCrawlUseCase` | `SummarizeCrawlService` |
| `crawler` | `FileDescriber` | `DescribeFile` | `DescribeFileUseCase` | `DescribeFileService` |
| `crawler` | `FileLister` | `ListFiles` | `ListFilesUseCase` | `ListFilesService` |
| `crawler` | `HealthChecker` | `CheckHealth` | `CheckHealthUseCase` | `CheckHealthService` |
| `crawler` | `HealthDescriber` | `DescribeHealth` | `DescribeHealthUseCase` | `DescribeHealthService` |
| `crawler` | `NodeDescriber` | `DescribeNode` | `DescribeNodeUseCase` | `DescribeNodeService` |
| `crawler` | `NodeMetricLister` | `ListNodeMetrics` | `ListNodeMetricsUseCase` | `ListNodeMetricsService` |
| `crawler` | `ShutdownRequester` | `RequestShutdown` | `RequestShutdownUseCase` | `RequestShutdownService` |
| `crawler` | `SourceDescriber` | `DescribeSource` | `DescribeSourceUseCase` | `DescribeSourceService` |
| `crawler` | `SourceLister` | `ListSources` | `ListSourcesUseCase` | `ListSourcesService` |
| `crawler` | `SourceNameDescriber` | `DescribeSourceName` | `DescribeSourceNameUseCase` | `DescribeSourceNameService` |
| `template_checks` | `LogicFreeChecker` | `CheckLogicFree` | `CheckLogicFreeUseCase` | `CheckLogicFreeService` |
| `template_checks` | `TemplateAttributeLister` | `ListTemplateAttributes` | `ListTemplateAttributesUseCase` | `ListTemplateAttributesService` |
| `vex_checks` | `AppliedClaimsChecker` | `CheckAppliedClaims` | `CheckAppliedClaimsUseCase` | `CheckAppliedClaimsService` |
| `vex_checks` | `ClaimCoverageChecker` | `CheckClaimCoverage` | `CheckClaimCoverageUseCase` | `CheckClaimCoverageService` |
| `vex_checks` | `ImageClaimsChecker` | `CheckImageClaims` | `CheckImageClaimsUseCase` | `CheckImageClaimsService` |

### C2. Counts

Over `packages docs/contributing .claude ast-grep tach.toml pyproject.toml`, with `git grep -o -w -E`:

| Names | Occurrences | Files |
|---|---|---|
| the 23 ports' | 206 | 81 |
| the 23 ports', without `-w` (the fakes' classes, compound names) | 352 | |
| the 23 implementations' | 190 | 63 |
| the 23 ports' in snake case (`catalog_merger`), module names included | 519 | 95 |
| the same, without `-w` | 574 | |
| `NotificationService`, `notification_service` | 140 | 30 |

- The only class of `src` whose name ends with `Service` or `UseCase`: `NotificationService`
  (`git grep -n -E '^\s*class \w*(Service|UseCase)\b' -- 'packages/**'`).
- `application/use_cases/` holds one module without a class, the crawler's `paging.py`, and every other module one
  class; `vulture_whitelist.py` names none of them.
- The glossary's bar on `service` came with its `use case` row in `013252c0` (lot 1a's closing block, 2026-10-18),
  with no reason recorded.
