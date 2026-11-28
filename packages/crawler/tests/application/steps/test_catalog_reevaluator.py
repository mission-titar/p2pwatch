"""A changed policy re-judges every catalogued file at the start, then stores its fingerprint
unless a file was skipped, and notifies what the pass did.

Real engine and SQLite stores, the real file judge and dispatch step over fakes. Each file under
test is seeded through ``observation_store.record_observation`` so the scan reaches it.
"""

import asyncio
import sqlite3
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.micros import instant_to_micros
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_scan_reader import (
    SqliteCatalogScanReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.ports.driven.catalog_scan_reader import CatalogScanReader
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.file_target_decision import DatedDecision, Retraction
from p2pwatch.domain.identifiers import Keyword, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord, MatchingEngine, to_record
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.notification import Notification, RelayedLogLine
from p2pwatch.domain.observability.policy import Audience
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.store_error import StoreError
from p2pwatch.domain.wake_subject import WakeSubject
from tests.fakes.adapters.driven.fake_buggy_observation_reader import FakeBuggyObservationReader
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_policy_fingerprint_store import FakePolicyFingerprintStore
from tests.fakes.adapters.driven.fake_raising_catalog_scan_reader import (
    FakeRaisingCatalogScanReader,
)
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.adapters.driven.fake_wall_clock import FakeWallClock
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.application.steps.observability_dispatcher import ObservabilityOverFakes
from tests.support.catalog_rows import count_decisions, decision_node_ids, decision_tiers

_NODE_ID = NodeId("n1")
_FINGERPRINT = "policy-2"
_HASH_DL = "31d6cfe0d16ae931b73c59d7e0c089c0"
_HASH_CAT = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
_HASH_MULTI = "dddddddddddddddddddddddddddddddd"
_DL_NAME = "Keroro N°062A Les demoiselles cambrioleuses.avi"
_CAT_NAME = "keroro something.avi"
_MULTI_NAME = "Keroro 062 teletoon.avi"  # → 062A + 062B download (post-fan-out)


def _report(severity: Severity, *, message: str) -> tuple[Audience, Notification]:
    return (
        Audience.OPERATIONS,
        RelayedLogLine(message=message, severity=severity, node_id=_NODE_ID),
    )


class _Reevaluation:
    """A ``CatalogReevaluator`` over the real stores, its outputs landing in fakes: the file
    judge's events in ``observability``, the pass's in ``reports``."""

    def __init__(
        self,
        observation_store: SqliteObservationStore,
        *,
        decision_store: SqliteDecisionStore,
        catalog_scan_reader: CatalogScanReader,
        engine: MatchingEngine,
        wall_clock: FakeWallClock,
        stored_fingerprint: str | None = "policy-1",
        progress_every_files: int = 200,
        buggy_files: frozenset[str] = frozenset(),
    ) -> None:
        self.fingerprints = FakePolicyFingerprintStore(stored_fingerprint=stored_fingerprint)
        self.observability = ObservabilityOverFakes()
        self.reports = ObservabilityOverFakes()
        self.waker = FakeWaker()
        self.logger = FakeLogger()
        self.run_state = FakeRunStateStore()
        self.observation_reader = FakeBuggyObservationReader(
            observation_store, buggy_files=buggy_files
        )
        self.catalog_reevaluator = CatalogReevaluator(
            policy_fingerprint=_FINGERPRINT,
            policy_fingerprint_reader=self.fingerprints,
            policy_fingerprint_writer=self.fingerprints,
            file_judge=FileJudge(
                observation_reader=self.observation_reader,
                decision_writer=decision_store,
                decision_reader=decision_store,
                engine=engine,
                waker=self.waker,
                observability_dispatcher=self.observability.dispatcher,
                wall_clock=wall_clock,
                node_id=_NODE_ID,
            ),
            catalog_scan_reader=catalog_scan_reader,
            progress_every_files=progress_every_files,
            run_state_reader=self.run_state,
            monotonic_clock=FakeTime().monotonic,
            observability_dispatcher=self.reports.dispatcher,
            node_id=_NODE_ID,
            logger=self.logger,
        )

    async def run(self) -> None:
        await self.catalog_reevaluator.reevaluate_if_policy_changed()


def _reported_file(native_id: str, *, filename: str) -> ReportedFile:
    return ReportedFile(
        file=FileKey(network=Network.ED2K, native_id=native_id),
        filename=filename,
        size_bytes=234_000_000,
        source_count=3,
        keyword=Keyword("keroro"),
    )


@pytest.mark.asyncio
async def test_an_unchanged_policy_skips_the_re_evaluation(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
        stored_fingerprint=_FINGERPRINT,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [
        _report(Severity.INFO, message="Reevaluation: not needed, policy unchanged")
    ]
    assert decision_tiers(catalog_connection) == []
    assert reevaluation.fingerprints.set_calls == []


@pytest.mark.asyncio
async def test_without_a_stored_fingerprint_the_catalog_is_re_evaluated_then_it_is_stored(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
        stored_fingerprint=None,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [
        _report(Severity.INFO, message="Reevaluation: 0 files judged, 0 decisions changed")
    ]
    assert reevaluation.fingerprints.set_calls == [_FINGERPRINT]
    assert reevaluation.observability.logger.lines == []
    assert reevaluation.waker.woken_subjects == []


@pytest.mark.asyncio
async def test_a_catalog_unreadable_before_any_file_fails_the_pass_unfingerprinted(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )
    catalog_connection.close()  # the next start sees the old fingerprint and retries the pass

    with pytest.raises(StoreError, match="closed database"):
        await reevaluation.run()

    assert reevaluation.fingerprints.set_calls == []
    assert reevaluation.reports.notifications == []


@pytest.mark.asyncio
async def test_two_changed_rows_are_all_evaluated_and_written(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # Never decided: both will change.
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_CAT_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [
        _report(Severity.INFO, message="Reevaluation: 2 files judged, 2 decisions changed")
    ]
    assert reevaluation.fingerprints.set_calls == [_FINGERPRINT]
    tiers = dict(decision_tiers(catalog_connection))
    assert tiers == {_HASH_DL: "download", _HASH_CAT: "catalog"}
    assert decision_node_ids(catalog_connection) == {_NODE_ID}
    assert rows(
        catalog_connection, sql="SELECT DISTINCT decided_at_micros FROM match_decisions"
    ) == [{"decided_at_micros": instant_to_micros(wall_clock.now())}]
    # Iteration is ORDER BY native_id: "31d6..." sorts before "aaaa..." (ASCII '3' < 'a').
    assert [line.message for line in reevaluation.observability.logger.lines] == [
        f"decisions for {_DL_NAME} ({_HASH_DL}): 062A none → download",
        f"decisions for {_CAT_NAME} ({_HASH_CAT}): 001A none → catalog",
    ]
    assert reevaluation.waker.woken_subjects == [WakeSubject.DOWNLOAD]


@pytest.mark.asyncio
async def test_unchanged_row_is_evaluated_but_not_written(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_CAT_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    candidate = _reported_file(_HASH_CAT, filename=_CAT_NAME).to_candidate()
    decisions = engine.evaluate_file((candidate,))
    assert decisions  # non-empty
    # pre-seed the "already correct" verdict
    decision_store.record_decisions(
        [
            DatedDecision(
                file=FileKey(network=Network.ED2K, native_id=_HASH_CAT),
                decision=to_record(decisions[0]),
                decided_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        ]
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [
        _report(Severity.INFO, message="Reevaluation: 1 files judged, 0 decisions changed")
    ]
    assert count_decisions(catalog_connection) == 1
    assert reevaluation.observability.logger.lines == []
    assert reevaluation.waker.woken_subjects == []


@pytest.mark.asyncio
async def test_a_refused_write_on_one_file_skips_it_in_one_line_and_the_pass_runs_again(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_CAT_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    # TEST trigger: makes the match_decisions INSERT fail for ONE hash only -> that row's
    # helper call raises StoreError, the other row must still be processed.
    catalog_connection.execute(
        "CREATE TRIGGER boom BEFORE INSERT ON match_decisions"
        f" WHEN NEW.file_id = x'{FileKey(network=Network.ED2K, native_id=_HASH_DL).file_id.hex()}'"
        " BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert decision_tiers(catalog_connection) == [(_HASH_CAT, "catalog")]
    assert (
        decision_store.read_latest_decisions(FileKey(network=Network.ED2K, native_id=_HASH_DL))
        == {}
    )
    assert reevaluation.logger.lines == [  # no trace: a refused write is no bug
        LoggedLine(
            level="error",
            message=f"re-evaluation failed on file=ed2k:{_HASH_DL} (injected failure):"
            " file skipped, the pass goes on",
        )
    ]
    assert reevaluation.fingerprints.set_calls == []  # the pass runs again at the next start
    assert reevaluation.reports.notifications == [
        _report(
            Severity.WARNING,
            message="Reevaluation: 1 of 2 files judged, 1 decisions changed, 1 skipped"
            " (their decisions may be stale)",
        )
    ]


@pytest.mark.asyncio
async def test_backfill_retracts_a_legacy_arbitrary_target_row(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # §10: an old "unidentified" row under an arbitrary target_id (001A/catalog) is retracted
    # by the set-diff when the file becomes identified (062A + 062B) on the re-evaluation pass.
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_MULTI, filename=_MULTI_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    decision_store.record_decisions(
        [
            DatedDecision(
                file=FileKey(network=Network.ED2K, native_id=_HASH_MULTI),
                decision=DecisionRecord(
                    target_id=TargetId("001A"), rule_name="keroro_large", tier=DecisionTier.CATALOG
                ),
                decided_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        ]
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [  # 062A + 062B + retract 001A
        _report(Severity.INFO, message="Reevaluation: 1 files judged, 3 decisions changed")
    ]
    assert decision_store.read_latest_decisions(
        FileKey(network=Network.ED2K, native_id=_HASH_MULTI)
    ) == {
        "062A": DecisionRecord(
            target_id=TargetId("062A"), rule_name="numero_nu_confirmed", tier=DecisionTier.DOWNLOAD
        ),
        "062B": DecisionRecord(
            target_id=TargetId("062B"), rule_name="numero_nu_confirmed", tier=DecisionTier.DOWNLOAD
        ),
        TargetId("001A"): Retraction(target_id=TargetId("001A")),
    }


@pytest.mark.asyncio
async def test_backfill_ignores_the_legacy_empty_sentinel(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # §10: the old whole-file retraction sentinel (target_id="") is invisible to the set-diff.
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_MULTI, filename=_MULTI_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    decision_store.record_decisions(
        [
            DatedDecision(
                file=FileKey(network=Network.ED2K, native_id=_HASH_MULTI),
                decision=Retraction(target_id=TargetId("")),
                decided_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        ]
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [  # only 062A + 062B; "" untouched
        _report(Severity.INFO, message="Reevaluation: 1 files judged, 2 decisions changed")
    ]
    assert set(
        decision_store.read_latest_decisions(FileKey(network=Network.ED2K, native_id=_HASH_MULTI))
    ) == {
        "062A",
        "062B",
    }
    assert rows(
        catalog_connection,
        sql="SELECT count(*) AS decision_count FROM match_decisions WHERE target_id = ''",
    ) == [{"decision_count": 1}]


@pytest.mark.asyncio
async def test_backfill_judges_a_hash_on_all_its_names_not_only_the_latest(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    fake_time: FakeTime,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    fake_time.advance(timedelta(minutes=1))  # the latest name matches nothing
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename="random.txt"),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert reevaluation.reports.notifications == [
        _report(Severity.INFO, message="Reevaluation: 1 files judged, 1 decisions changed")
    ]
    assert decision_store.read_latest_decisions(
        FileKey(network=Network.ED2K, native_id=_HASH_DL)
    ) == {
        "062A": DecisionRecord(
            target_id=TargetId("062A"), rule_name="id_segment_exact", tier=DecisionTier.DOWNLOAD
        )
    }


@pytest.mark.asyncio
async def test_progress_is_logged_at_each_multiple_of_the_cadence_only(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_CAT_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_MULTI, filename="random.txt"),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
        progress_every_files=2,
    )

    await reevaluation.run()

    assert reevaluation.logger.lines == [
        LoggedLine(level="info", message="catalogue re-evaluation: 2/3 files, 2 rows written")
    ]


@pytest.mark.asyncio
async def test_a_shutdown_requested_during_the_pass_stops_it_at_the_next_file_unfingerprinted(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    for native_id, filename in ((_HASH_DL, _DL_NAME), (_HASH_CAT, _CAT_NAME)):
        observation_store.record_observation(
            FileObservation(
                reported_file=_reported_file(native_id, filename=filename),
                observed_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        )
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
    )

    async def request_the_shutdown() -> None:
        """Runs only once the pass yields the loop, as a signal's or the webui's request does."""
        reevaluation.run_state.set_shutdown_requested()

    requesting = asyncio.create_task(request_the_shutdown())
    await reevaluation.run()
    await requesting

    assert reevaluation.logger.lines == [
        LoggedLine(
            level="info",
            message="catalogue re-evaluation stopped by the shutdown at 0/2 files: the policy "
            "fingerprint not stored, the pass runs again at the next start",
        )
    ]
    assert reevaluation.fingerprints.read_policy_fingerprint() == "policy-1"
    assert count_decisions(catalog_connection) == 0
    assert reevaluation.reports.notifications == []


def _record_three_files(
    observation_store: SqliteObservationStore, *, wall_clock: FakeWallClock
) -> None:
    """Three files, scanned in this order: ``_HASH_DL``, ``_HASH_CAT``, ``_HASH_MULTI``."""
    for native_id, filename in (
        (_HASH_DL, _DL_NAME),
        (_HASH_CAT, _CAT_NAME),
        (_HASH_MULTI, _MULTI_NAME),
    ):
        observation_store.record_observation(
            FileObservation(
                reported_file=_reported_file(native_id, filename=filename),
                observed_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        )


@pytest.mark.asyncio
async def test_a_bug_on_a_file_skips_it_alone_its_trace_logged_for_the_first_bug_only(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    _record_three_files(observation_store, wall_clock=wall_clock)
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        wall_clock=wall_clock,
        buggy_files=frozenset({_HASH_DL, _HASH_MULTI}),
    )

    await reevaluation.run()

    assert decision_tiers(catalog_connection) == [(_HASH_CAT, "catalog")]
    assert reevaluation.logger.lines == [
        LoggedLine(
            level="error",
            message=f"bug on file=ed2k:{_HASH_DL} (RuntimeError('bug on 31d6')): file skipped,"
            " the pass goes on",
            error=reevaluation.observation_reader.bugs[0],  # its trace
        ),
        LoggedLine(
            level="error",
            message=f"bug on file=ed2k:{_HASH_MULTI} (RuntimeError('bug on dddd')): file skipped,"
            " the pass goes on",
        ),
    ]
    assert reevaluation.fingerprints.set_calls == []  # the pass runs again at the next start
    assert reevaluation.reports.notifications == [
        _report(
            Severity.WARNING,
            message="Reevaluation: 1 of 3 files judged, 1 decisions changed, 2 skipped"
            " (their decisions may be stale)",
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "traced"),
    [(StoreError("a stored value cannot be read"), False), (RuntimeError("mapping bug"), True)],
    ids=["refused", "bug"],
)
async def test_a_scan_raising_after_two_files_ends_the_pass_the_file_left_skipped(
    *,
    observation_store: SqliteObservationStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
    error: Exception,
    traced: bool,
) -> None:
    _record_three_files(observation_store, wall_clock=wall_clock)
    reevaluation = _Reevaluation(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=FakeRaisingCatalogScanReader(catalog_scan_reader, files=2, error=error),
        engine=engine,
        wall_clock=wall_clock,
    )

    await reevaluation.run()

    assert dict(decision_tiers(catalog_connection)) == {_HASH_DL: "download", _HASH_CAT: "catalog"}
    assert reevaluation.logger.lines == [
        LoggedLine(
            level="error",
            message=f"catalogue re-evaluation: the scan failed at 2/3 files ({error}): the 1 left"
            " skipped",
            error=error if traced else None,
        )
    ]
    assert reevaluation.fingerprints.set_calls == []
    assert reevaluation.reports.notifications == [
        _report(
            Severity.WARNING,
            message="Reevaluation: 2 of 3 files judged, 2 decisions changed, 1 skipped"
            " (their decisions may be stale)",
        )
    ]
