# Backlog

What the project intends to do next. One entry per improvement, at most two lines, stating
what changes and why it is wanted. Every entry stands alone: it carries its own link, so
deleting any other entry leaves it intact.

Not a changelog and not a record. An entry is **deleted** when it ships or when it is
dropped, never annotated with what became of it. The history is in git and in
`agents/handoffs/`.

An agent adds an entry only after the operator has agreed to it.

## Debt

- **Test quality** (lot 3 of the gate tooling umbrella): every unit test keeps unique coverage of its unit, the others are
  pruned, mutmut proving no detected mutant is lost. D3 to D5 and D13 to D15 of `agents/specs/2026-10-14-gate-tooling-and-test-quality.md`, lot order in D12.
- **No wait left unarmed in a session**: an agent waiting on a background task is woken by a mechanism (a hook, a watchdog of the lead), not by an instruction, which did not prevent it: lot 4c's block 120 waited 7 hours with nothing running. Pitfalls of `agents/handoffs/2026-11-28 - handoff - v5 lot 4c what the operator sees.md`.
- **The tests stepping the virtual loop through a harness become coroutines**, which pytest-asyncio runs on the virtual
  loop, so that a test reads top to bottom and one way runs a test there. Section 6 of `agents/specs/2026-12-08-no-nested-definitions.md`.
- **When a callback typed by a Protocol stays** (a system function a test replaces, `subprocess.run`) **and when the class it calls
  replaces it** (a method of ours, `EventDispatch`), so the IDE follows the program past the lifecycle: one rule over the three packages' callbacks, settled in its own Discuss. Section 6 of `agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`.

## Must be done before the next release

- **v5 release readiness**: the thematic lots below, merged in this order, then release candidates checked on the
  operator's node. Umbrella spec: `agents/specs/2026-11-04-v5-release-readiness.md`.
  - **The driving ports' and the use cases' names**, which tell neither the interface from the implementation (`CatalogMerger`,
    `MergeCatalogs`) nor a class from a function: a lot of its own, its convention settled in its Discuss. Section 6 of `agents/specs/2026-12-09-main-runs-the-chosen-subcommand.md`.
  - **Lot 5, the webui**: database reads off the event loop, abandon and retry from the Node page, the heavy file page
    out of v5. D14 to D16 of the umbrella spec.
  - **Lot 6, the release chain**: release candidates as GitHub prereleases with their own image tags, never `latest`.
    D17, D18 and D23 of the umbrella spec.
  - **Lot 7, the migration guide and the docs**: rewritten last, against the behaviour lots 1 to 6 and the two composition
    lots leave, the last-resort exit and a webui serving nothing while a database is unreadable included. D19 and D20 of the umbrella spec.

- **The Grype scan back on p2pwatch right after the v5.0.0 tag**, once `latest` is published: one leg per image, `p2pwatch` and `p2pwatch-amule`, each with
  its versioned VEX and signed by `mission-titar/p2pwatch`, in place of v4's `mulewatch` leg. `.github/workflows/grype-scan.yml`, D21 of `agents/specs/2026-11-04-v5-release-readiness.md`.

## Features

- **Multi network**: a generic core driving one container per P2P client, renamed p2pwatch.
  Umbrella spec: `agents/specs/2026-10-08-multi-network-architecture.md`.
  - **Stage 5, new networks**: Soulseek (slskd), Direct Connect (AirDC++), Gnutella (gtk-gnutella),
    BitTorrent (Bitmagnet + qBittorrent); persistent and passive search ports with their first client, a `retry_after` on `SearchFailed` if slskd announces one, a free-space check per client output directory (the core's disk floor reads ed2k's only), `SourceObservation` refusing a server of another network than its file's, the config refusing two clients of one name. Stage 5 of `agents/specs/2026-10-08-multi-network-architecture.md`.

- **Sort the files view by first seen**: a `first_seen` key beside `last_seen`, timed on the node's catalog
  inside the container. Sort allowlist: `agents/specs/2026-06-22-webui-catalogue-design.md` §3.1.

- **The webui in the visitor's time zone**: UTC rendered, the browser converts each date with JavaScript; needs
  `.claude/CLAUDE.md`'s "Python only" amended and a JS test chain. Section 6's "Adjacent backlog items" of `agents/specs/2026-10-13-append-only-source-points.md`.

## Technical improvements

- **`merge` refuses a source whose schema is not the node's**: a catalog at the current version whose declarations
  differ (a fork's, a dev database, a pre-lot build's). Section 7 of `agents/specs/2026-11-01-strict-catalog.md`.

- **Mutation testing in the gate**: mutmut run cold on a pull request's impact set, from the per-test coverage, so
  a test that stops detecting a fault fails the gate. D13 of `agents/specs/2026-10-14-gate-tooling-and-test-quality.md`.

- **Contract tests for the fakes of outside systems**: each suite run against the real system (amuled, apprise, GitHub,
  Gluetun) under the integration markers, never against a fake server. Section "Backlog" of `agents/specs/2026-10-25-fake-contract-tests.md`.

- **A generic way to write the tests' stubs and spies**: one typed mechanism for all of them, where a call no stub
  expects fails the test, in place of a class per port. Candidates measured in `agents/reference/2026-10-25-stub-and-spy-libraries.md`.

## Postponed

- **Adopt ty**, first as the gate's type checker in mypy's place, then as Serena's language server, once it reaches
  parity. Section "ty: the parity conditions" of `agents/specs/2026-10-17-serena-and-the-language-servers.md`.

- **A rule test naming no rule fails the gate**: raise the `ast-grep-cli` floor once `ast-grep test` fails on a test
  whose rule id no rule declares, as asked by https://github.com/ast-grep/ast-grep/issues/2994 (its PR #3000 unmerged).

- **Drop the wxWidgets build of the aMule image** once its Debian base ships wx 3.2.12 or the fix: likely sid first,
  so trixie only through a stable backport, else forky. D6 of `agents/specs/2026-11-04-v5-amule-container.md`.
