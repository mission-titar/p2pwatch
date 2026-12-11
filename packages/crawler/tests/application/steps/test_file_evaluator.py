"""Tests for ``FileEvaluator`` (spec §7): set diff keyed by (hash, target_id).

Real engine + real SQLite stores; ``waker``, ``wall_clock`` and the dispatch are fakes.
``_record`` observes the name first: the evaluator reads every name the catalog knows.
"""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.micros import instant_to_micros
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.file_evaluator import FileEvaluator
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.file_target_decision import DatedDecision, FileTargetDecision, Retraction
from p2pwatch.domain.identifiers import Keyword, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord, MatchingEngine
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.events import DecisionChange, DecisionsRecorded
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.store_error import StoreError
from p2pwatch.domain.wake_subject import WakeSubject
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_ticking_wall_clock import FakeTickingWallClock
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.adapters.driven.fake_wall_clock import FakeWallClock
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.catalog_rows import count_decisions, decision_node_ids, insert_file

_NODE_ID = NodeId("n1")
_HASH_DL = "31d6cfe0d16ae931b73c59d7e0c089c0"
_HASH_CAT = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
_HASH_DISCARD = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
_HASH_NEVER = "cccccccccccccccccccccccccccccccc"
_HASH_MULTI = "dddddddddddddddddddddddddddddddd"
_DL_NAME = "Keroro N°062A Les demoiselles cambrioleuses.avi"
_CAT_NAME = "keroro something.avi"
_DISCARD_NAME = "random.txt"
_MULTI_NAME = "Keroro 062 teletoon.avi"  # bare number + source marker → 062A + 062B download
# A file that pins a STABLE, specific target via its unique title (062A/notify/title_review),
# unlike _CAT_NAME whose catch-all target_id is an arbitrary min-key over the present targets.
_NOTIFY_NAME = "Keroro Les demoiselles cambrioleuses.avi"
_TITLE_A, _TITLE_B = "Les demoiselles cambrioleuses", "Le grand combat sous-marin"
_SIZE = 234_000_000
_ID_SEGMENT_DOWNLOAD = DecisionRecord(
    target_id=TargetId("062A"), rule_name="id_segment_exact", tier=DecisionTier.DOWNLOAD
)


def _key(native_id: str) -> FileKey:
    return FileKey(network=Network.ED2K, native_id=native_id)


def _title_review(target_id: str) -> DecisionRecord:
    """The notify decision ``_seed_decision`` records, and the one ``_NOTIFY_NAME`` takes."""
    return DecisionRecord(
        target_id=TargetId(target_id), rule_name="title_review", tier=DecisionTier.NOTIFY
    )


def _numero_nu(target_id: str) -> DecisionRecord:
    """The download decision ``_MULTI_NAME`` takes for each of its segments."""
    return DecisionRecord(
        target_id=TargetId(target_id), rule_name="numero_nu_confirmed", tier=DecisionTier.DOWNLOAD
    )


def _change(
    target_id: str,
    *,
    title: str,
    previous: FileTargetDecision | None,
    new: FileTargetDecision,
) -> DecisionChange:
    return DecisionChange(
        target_id=TargetId(target_id), title=title, previous_decision=previous, new_decision=new
    )


def _decisions(
    native_id: str, *, filename: str, changes: Sequence[DecisionChange]
) -> DecisionsRecorded:
    """The event the evaluator dispatches for the file, every name of it the same size."""
    return DecisionsRecorded(
        file=_key(native_id),
        filename=filename,
        size_bytes=_SIZE,
        changes=tuple(changes),
        node_id=_NODE_ID,
    )


def _retracted(target_id: str, *, title: str) -> DecisionChange:
    """A target seeded by ``_seed_decision`` that no name supports any more."""
    retraction = Retraction(target_id=TargetId(target_id))
    return _change(target_id, title=title, previous=_title_review(target_id), new=retraction)


_DL_DECIDED = _change("062A", title=_TITLE_A, previous=None, new=_ID_SEGMENT_DOWNLOAD)
_MULTI_DECIDED = (
    _change("062A", title=_TITLE_A, previous=None, new=_numero_nu("062A")),
    _change("062B", title=_TITLE_B, previous=None, new=_numero_nu("062B")),
)


def _reported_file(native_id: str, *, filename: str, sources: int = 3) -> ReportedFile:
    return ReportedFile(
        file=FileKey(network=Network.ED2K, native_id=native_id),
        filename=filename,
        size_bytes=_SIZE,
        source_count=sources,
        keyword=Keyword("keroro"),
    )


def _seed_decision(
    decision_store: SqliteDecisionStore,
    *,
    native_id: str,
    target_id: TargetId,
    decided_at: datetime,
    node_id: NodeId = _NODE_ID,
) -> None:
    decision_store.record_decisions(
        [
            DatedDecision(
                file=_key(native_id),
                decision=DecisionRecord(
                    target_id=target_id, rule_name="title_review", tier=DecisionTier.NOTIFY
                ),
                decided_at=decided_at,
                node_id=node_id,
            )
        ]
    )


def _file_evaluator(
    observation_store: SqliteObservationStore,
    *,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    waker: FakeWaker,
    event_dispatcher: FakeEventDispatcher,
    wall_clock: WallClock,
) -> FileEvaluator:
    return FileEvaluator(
        observation_reader=observation_store,
        decision_writer=decision_store,
        decision_reader=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=event_dispatcher,
        wall_clock=wall_clock,
        node_id=_NODE_ID,
    )


async def _record(
    native_id: str,
    *,
    filename: str,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    waker: FakeWaker,
    event_dispatcher: FakeEventDispatcher,
    wall_clock: FakeWallClock,
) -> int:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(native_id, filename=filename),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    evaluator = _file_evaluator(
        observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=event_dispatcher,
        wall_clock=wall_clock,
    )
    return await evaluator.evaluate(
        _key(native_id),
        base_candidate=_reported_file(native_id, filename=filename).to_candidate(),
    )


@pytest.mark.asyncio
async def test_new_decision_is_recorded_emitted_and_nudged(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_DL,
        filename=_DL_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 1
    assert rows(catalog_connection, sql="SELECT target_id, tier FROM match_decisions") == [
        {"target_id": "062A", "tier": "download"}
    ]
    assert decision_node_ids(catalog_connection) == {_NODE_ID}
    assert dispatch.events == [_decisions(_HASH_DL, filename=_DL_NAME, changes=[_DL_DECIDED])]
    assert waker.woken_subjects == [WakeSubject.DOWNLOAD]


@pytest.mark.asyncio
async def test_multi_segment_file_records_both_segments_then_is_idempotent(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_MULTI,
        filename=_MULTI_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 2
    assert rows(
        catalog_connection, sql="SELECT target_id, rule_name, tier FROM match_decisions ORDER BY id"
    ) == [
        {"target_id": "062A", "rule_name": "numero_nu_confirmed", "tier": "download"},
        {"target_id": "062B", "rule_name": "numero_nu_confirmed", "tier": "download"},
    ]
    assert dispatch.events == [
        _decisions(_HASH_MULTI, filename=_MULTI_NAME, changes=_MULTI_DECIDED)
    ]
    assert waker.woken_subjects == [WakeSubject.DOWNLOAD, WakeSubject.DOWNLOAD]
    again = await _record(
        _HASH_MULTI,
        filename=_MULTI_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert again == 0
    assert count_decisions(catalog_connection) == 2


@pytest.mark.asyncio
async def test_a_refused_second_decision_writes_none_and_the_next_evaluation_redoes_them(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    catalog_connection.execute(
        "CREATE TRIGGER refuse_062b BEFORE INSERT ON match_decisions WHEN NEW.target_id = '062B'"
        " BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    with pytest.raises(StoreError, match="injected failure"):
        await _record(
            _HASH_MULTI,
            filename=_MULTI_NAME,
            observation_store=observation_store,
            decision_store=decision_store,
            engine=engine,
            waker=waker,
            event_dispatcher=dispatch,
            wall_clock=wall_clock,
        )
    assert decision_store.read_latest_decisions(_key(_HASH_MULTI)) == {}
    assert (dispatch.events, waker.woken_subjects) == ([], [])
    catalog_connection.execute("DROP TRIGGER refuse_062b")
    written = await _record(
        _HASH_MULTI,
        filename=_MULTI_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 2
    assert dispatch.events == [
        _decisions(_HASH_MULTI, filename=_MULTI_NAME, changes=_MULTI_DECIDED)
    ]


@pytest.mark.asyncio
async def test_changed_decision_is_reappended_emitted_and_nudged(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    await _record(
        _HASH_DL,
        filename=_NOTIFY_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    written = await _record(
        _HASH_DL,
        filename=_DL_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 1
    tiers = [
        decision["tier"]
        for decision in rows(catalog_connection, sql="SELECT tier FROM match_decisions ORDER BY id")
    ]
    assert tiers == ["notify", "download"]
    notify = _title_review("062A")
    assert dispatch.events == [
        _decisions(
            _HASH_DL,
            filename=_NOTIFY_NAME,
            changes=[_change("062A", title=_TITLE_A, previous=None, new=notify)],
        ),
        _decisions(
            _HASH_DL,
            filename=_NOTIFY_NAME,
            changes=[_change("062A", title=_TITLE_A, previous=notify, new=_ID_SEGMENT_DOWNLOAD)],
        ),
    ]
    assert waker.woken_subjects == [WakeSubject.DOWNLOAD]


@pytest.mark.asyncio
async def test_unchanged_decision_is_not_reappended_emitted_or_signalled(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    first = await _record(
        _HASH_CAT,
        filename=_CAT_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    second = await _record(
        _HASH_CAT,
        filename=_CAT_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert (first, second) == (1, 0)
    assert count_decisions(catalog_connection) == 1
    assert len(dispatch.events) == 1
    assert waker.woken_subjects == []


@pytest.mark.asyncio
async def test_a_target_no_name_supports_is_retracted_without_nudge(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_DISCARD_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    _seed_decision(
        decision_store,
        native_id=_HASH_CAT,
        target_id=TargetId("062A"),
        decided_at=wall_clock.now(),
        node_id=NodeId("seed-node"),
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_CAT,
        filename=_DISCARD_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 1
    assert decision_store.read_latest_decisions(_key(_HASH_CAT)) == {
        TargetId("062A"): Retraction(target_id=TargetId("062A"))
    }
    assert decision_node_ids(catalog_connection) == {"seed-node", _NODE_ID}
    assert dispatch.events == [
        _decisions(_HASH_CAT, filename=_DISCARD_NAME, changes=[_retracted("062A", title=_TITLE_A)])
    ]
    assert waker.woken_subjects == []


@pytest.mark.asyncio
async def test_every_unsupported_target_is_retracted(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_MULTI, filename=_DISCARD_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    _seed_decision(
        decision_store,
        native_id=_HASH_MULTI,
        target_id=TargetId("062A"),
        decided_at=wall_clock.now(),
    )
    _seed_decision(
        decision_store,
        native_id=_HASH_MULTI,
        target_id=TargetId("062B"),
        decided_at=wall_clock.now(),
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_MULTI,
        filename=_DISCARD_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 2
    assert decision_store.read_latest_decisions(_key(_HASH_MULTI)) == {
        TargetId("062A"): Retraction(target_id=TargetId("062A")),
        TargetId("062B"): Retraction(target_id=TargetId("062B")),
    }
    assert dispatch.events == [
        _decisions(
            _HASH_MULTI,
            filename=_DISCARD_NAME,
            changes=[_retracted("062A", title=_TITLE_A), _retracted("062B", title=_TITLE_B)],
        )
    ]


@pytest.mark.asyncio
async def test_already_retracted_then_none_is_a_no_op(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_DISCARD_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    _seed_decision(
        decision_store, native_id=_HASH_CAT, target_id=TargetId("062A"), decided_at=wall_clock.now()
    )
    decision_store.record_decisions(
        [
            DatedDecision(
                file=_key(_HASH_CAT),
                decision=Retraction(target_id=TargetId("062A")),
                decided_at=wall_clock.now(),
                node_id=_NODE_ID,
            )
        ]
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_CAT,
        filename=_DISCARD_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 0
    assert dispatch.events == []


@pytest.mark.asyncio
async def test_never_matched_then_none_is_a_no_op(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_NEVER,
        filename=_DISCARD_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 0
    assert count_decisions(catalog_connection) == 0
    assert dispatch.events == []
    assert waker.woken_subjects == []


@pytest.mark.asyncio
async def test_non_download_tier_decision_does_not_nudge_the_download_subject(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = await _record(
        _HASH_CAT,
        filename=_CAT_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert written == 1
    assert waker.woken_subjects == []


@pytest.mark.asyncio
async def test_a_second_name_that_matches_nothing_does_not_retract_the_first(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # Regression (spec amuleapi-migration §8.4): names of one hash used to alternate decisions.
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = [
        await _record(
            _HASH_DL,
            filename=name,
            observation_store=observation_store,
            decision_store=decision_store,
            engine=engine,
            waker=waker,
            event_dispatcher=dispatch,
            wall_clock=wall_clock,
        )
        for name in (_DL_NAME, _DISCARD_NAME, _DL_NAME, _DISCARD_NAME)
    ]
    assert written == [1, 0, 0, 0]
    assert decision_store.read_latest_decisions(_key(_HASH_DL)) == {"062A": _ID_SEGMENT_DOWNLOAD}


@pytest.mark.asyncio
async def test_a_weaker_name_seen_again_does_not_downgrade_the_decision(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    written = [
        await _record(
            _HASH_DL,
            filename=name,
            observation_store=observation_store,
            decision_store=decision_store,
            engine=engine,
            waker=waker,
            event_dispatcher=dispatch,
            wall_clock=wall_clock,
        )
        for name in (_NOTIFY_NAME, _DL_NAME, _NOTIFY_NAME, _DL_NAME)
    ]
    assert written == [1, 1, 0, 0]
    assert (
        decision_store.read_latest_decisions(_key(_HASH_DL))[TargetId("062A")]
        == _ID_SEGMENT_DOWNLOAD
    )


@pytest.mark.asyncio
async def test_the_event_names_the_file_by_its_most_sourced_name(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_DL, filename=_DL_NAME, sources=9),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    await _record(
        _HASH_DL,
        filename=_NOTIFY_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    assert dispatch.events == [_decisions(_HASH_DL, filename=_DL_NAME, changes=[_DL_DECIDED])]


@pytest.mark.asyncio
async def test_a_target_gone_from_the_targets_is_retracted(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_CAT, filename=_DISCARD_NAME),
            observed_at=wall_clock.now(),
            node_id=_NODE_ID,
        )
    )
    _seed_decision(
        decision_store, native_id=_HASH_CAT, target_id=TargetId("999Z"), decided_at=wall_clock.now()
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    await _record(
        _HASH_CAT,
        filename=_DISCARD_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    # The target gone, its change carries no title.
    assert dispatch.events == [
        _decisions(_HASH_CAT, filename=_DISCARD_NAME, changes=[_retracted("999Z", title="")])
    ]


@pytest.mark.asyncio
async def test_a_file_never_observed_raises_naming_it_before_any_write(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # Only a forged merge source brings such a file, and the evaluator runs on observed files only.
    insert_file(catalog_connection, native_id=_HASH_CAT, size_bytes=1)
    _seed_decision(
        decision_store, native_id=_HASH_CAT, target_id=TargetId("062A"), decided_at=wall_clock.now()
    )
    dispatch, waker = FakeEventDispatcher(), FakeWaker()
    evaluator = _file_evaluator(
        observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=waker,
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )
    with pytest.raises(RuntimeError, match=_HASH_CAT):
        await evaluator.evaluate(
            _key(_HASH_CAT),
            base_candidate=_reported_file(_HASH_CAT, filename=_DISCARD_NAME).to_candidate(),
        )
    assert count_decisions(catalog_connection) == 1
    assert dispatch.events == []


@pytest.mark.asyncio
async def test_each_row_carries_the_instant_read_right_before_its_write(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
) -> None:
    start = datetime(2026, 6, 12, tzinfo=UTC)
    seeded_at = start - timedelta(days=1)
    observation_store.record_observation(
        FileObservation(
            reported_file=_reported_file(_HASH_MULTI, filename=_MULTI_NAME),
            observed_at=seeded_at,
            node_id=_NODE_ID,
        )
    )
    _seed_decision(
        decision_store, native_id=_HASH_MULTI, target_id=TargetId("001A"), decided_at=seeded_at
    )
    evaluator = _file_evaluator(
        observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=FakeWaker(),
        event_dispatcher=FakeEventDispatcher(),
        wall_clock=FakeTickingWallClock(FakeTime(start)),
    )
    await evaluator.evaluate(
        _key(_HASH_MULTI),
        base_candidate=_reported_file(_HASH_MULTI, filename=_MULTI_NAME).to_candidate(),
    )
    assert rows(
        catalog_connection,
        sql="SELECT target_id, tier, decided_at_micros FROM match_decisions ORDER BY id",
    ) == [
        {"target_id": "001A", "tier": "notify", "decided_at_micros": instant_to_micros(seeded_at)},
        {"target_id": "062A", "tier": "download", "decided_at_micros": instant_to_micros(start)},
        {
            "target_id": "062B",
            "tier": "download",
            "decided_at_micros": instant_to_micros(start + timedelta(minutes=1)),
        },
        {
            "target_id": "001A",
            "tier": "retracted",
            "decided_at_micros": instant_to_micros(start + timedelta(minutes=2)),
        },
    ]


@pytest.mark.asyncio
async def test_nothing_is_awaited_between_a_decision_s_write_and_its_notification(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_connection: sqlite3.Connection,
    engine: MatchingEngine,
    wall_clock: FakeWallClock,
) -> None:
    # The next evaluation sees no change, so an iteration cut between the two would lose it for
    # good.
    dispatch = FakeEventDispatcher()
    dispatch.watch_for_a_suspension()

    await _record(
        _HASH_DL,
        filename=_DL_NAME,
        observation_store=observation_store,
        decision_store=decision_store,
        engine=engine,
        waker=FakeWaker(),
        event_dispatcher=dispatch,
        wall_clock=wall_clock,
    )

    assert count_decisions(catalog_connection) == 1
    assert dispatch.suspended_before_each_event == [False]
