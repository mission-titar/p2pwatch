# Handoff: the tests stepping the virtual loop through a harness are coroutines (tier Direct)

Ships the backlog's "The tests stepping the virtual loop through a harness become coroutines" (Debt), entered by
section 6 of `agents/specs/2026-12-08-no-nested-definitions.md`, whose D6 it extends to the harnesses. Tier Direct, one
block, the operator's decision of 2026-12-10: no design decision was left open. The block's base is `main` at
`b64ab7d0`.

## Current state

- **One way runs a test on the virtual loop**: the test is a coroutine marked `virtual_time` and `asyncio`, which
  pytest-asyncio runs on a `VirtualLoop`, and reads its loop with `running_virtual_loop()`. No test calls
  `run_until_complete` on the virtual loop any more.
- **A harness built by a fixture is an async fixture** (`@pytest_asyncio.fixture`): `searches`
  (`test_keyword_search.py`) and `node_on` (`test_crawl_composer.py`) build it on `running_virtual_loop()`. Its
  methods that stepped the loop (`run_for`, `supervise_for`, `alert_changes`, `alerts_minute_by_minute`) are
  coroutines the tests await. A helper that only handed the loop on reads it itself (`_supervise_until`,
  `_watched_until`, `_health_keeping`, `_open_at`); a test that uses the loop itself reads it once
  (`loop = running_virtual_loop()`).
- **The `virtual_loop` fixture is gone**, with the hook's refusal of a marked test requesting it, that refusal's
  pytester test, and `pytester` from the conftest's `pytest_plugins`, which loaded it for that test alone.
- 53 test functions converted: `test_supervisor.py` 16, `test_keyword_search.py` 20, `test_crawl_composer.py` 9,
  `test_crawl_composer_notification_sending.py` 3, `test_webui_thread_watch.py` 2, `test_status_watcher.py` 1,
  `test_crawl_composer_searches.py` 1, `test_faulthandler_exit_timer.py` 1, the last reading the loop without
  stepping it.

## Evidence

- `uv run poe check`: `GATE GREEN`, no warning line in its output.
- The crawler's collected ids (`pytest --collect-only -q -m ''`): 3238 before, 3237 after; the difference is the
  pytester test deleted and 7 tests renamed (below), every other id unchanged.
- Each test file's count of `assert` statements and `pytest.raises` calls (the `ast` count of appendix B of the
  2026-12-08 spec): unchanged in all 426 files.
- The block: 380 changed lines, 12 files.
- A probe (`@pytest_asyncio.fixture` reading `running_virtual_loop()`, a sync fixture over it, two marked tests):
  both pass, the fixture on the test's own `VirtualLoop`; without the mark, the fixture raises
  `RuntimeError: ... mark it virtual_time`.

## Pitfalls learned

- **`async def` adds 6 characters**: past 100 columns, ruff formats a test with no parameter as `-> (`, `None`, `):`,
  and a name over 83 characters still breaks E501, which nothing in the tree silences. Seven names were shortened,
  their meaning kept: six in `test_supervisor.py`, one in `test_webui_thread_watch.py`.
- **A test that only reads a harness becomes a coroutine too**: the harness fixture reads the virtual loop, which
  pytest-asyncio's hook gives only to async tests (pitfall of 2026-12-08). Five such tests: the job lists and time
  limits of the composer's tests, a search's name, the faulthandler exit set after a delay.

## Accepted limits

- `test_amule_api_client_contracts.py` still steps a loop with `run_until_complete`: asyncio's own, not the virtual
  one, from the contracts' synchronous fixtures. Outside the entry's wording.

## Not validated

- Nothing outside the crawler's unit suite: no integration suite reads the virtual loop.

## Next step

The operator reads and merges the pull request (`gh pr merge --rebase`). Then, as the 2026-12-09 handoff states, the
lot of the driving ports' and the use cases' names (`BACKLOG.md`), then lot 5 of the v5, the webui. This lot changes
only tests and documents: no release.
