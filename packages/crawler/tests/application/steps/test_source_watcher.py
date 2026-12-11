"""Source tracking: the sources of each of our downloads the client lists, read every
``sources_interval`` from one iteration's start to the next one's, recorded and alerted on."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_observation_store import (
    SqliteSourceObservationStore,
)
from p2pwatch.application.steps.download_labeler import DownloadLabeler
from p2pwatch.application.steps.source_watcher import SourceWatcher
from p2pwatch.domain.client_errors import ClientUnreachableError, ReadRejectedError
from p2pwatch.domain.download.states import DownloadState
from p2pwatch.domain.file_key import Network
from p2pwatch.domain.identifiers import ClientName
from p2pwatch.domain.json_object_text import JsonObjectText
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.events import (
    SourceFirstUseful,
    SourceReappeared,
    TargetTitle,
)
from p2pwatch.domain.source import (
    LatestSourceObservation,
    SourceKey,
    SourceObservation,
    SourceReading,
    SourceRole,
)
from p2pwatch.domain.store_error import StoreError
from tests.fakes.adapters.driven.fake_decision_reader import FakeDecisionReader
from tests.fakes.adapters.driven.fake_download_client import FakeDownloadClient
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_observation_reader import FakeObservationReader
from tests.fakes.adapters.driven.fake_source_client import FakeSourceClient
from tests.fakes.adapters.driven.fake_source_observation_store import FakeSourceObservationStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_tracked_download_store import FakeTrackedDownloadStore
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import catalog_scope
from tests.support.application.steps.download_cycle import (
    HASH_A,
    HASH_B,
    HASH_C,
    NODE_ID,
    TARGETS,
    candidate,
    key,
    observation,
    status,
)
from tests.support.catalog_rows import insert_file, source_variant_node_ids

# A refused read is the client unavailable, as an unreachable one is.
_UNAVAILABLE = [ClientUnreachableError("daemon down"), ReadRejectedError("amuled_rejected")]


def _source_watcher(
    *,
    client: FakeDownloadClient,
    source_client: FakeSourceClient | None = None,
    tracked_download_store: FakeTrackedDownloadStore,
    decision_reader: FakeDecisionReader | None = None,
    observation_reader: FakeObservationReader | None = None,
    event_dispatcher: FakeEventDispatcher | None = None,
    sources: FakeSourceObservationStore | SqliteSourceObservationStore | None = None,
    fake_time: FakeTime | None = None,
    sources_interval: timedelta = timedelta(seconds=300),
    time_between_source_reads: timedelta = timedelta(seconds=60),
    logger: FakeLogger | None = None,
) -> SourceWatcher:
    fake_time = fake_time or FakeTime()
    sources = sources or FakeSourceObservationStore()
    return SourceWatcher(
        client_name=ClientName("amuled"),
        download_client=client,
        source_client=source_client or FakeSourceClient(),
        tracked_download_reader=tracked_download_store,
        source_observation_writer=sources,
        source_observation_reader=sources,
        download_labeler=DownloadLabeler(
            observation_reader=observation_reader or FakeObservationReader(),
            decision_reader=decision_reader or FakeDecisionReader(),
            tracked_download_reader=tracked_download_store,
            targets=TARGETS,
        ),
        reappeared_after=timedelta(hours=12),
        sources_interval=sources_interval,
        time_between_source_reads=time_between_source_reads,
        wall_clock=fake_time.wall,
        monotonic_clock=fake_time.monotonic,
        event_dispatcher=event_dispatcher or FakeEventDispatcher(),
        node_id=NODE_ID,
        logger=logger or FakeLogger(),
    )


def _reading(name: str, *, role: SourceRole | None = SourceRole.QUEUED) -> SourceReading:
    return SourceReading(
        source=SourceKey(network=Network.ED2K, native_id="1f" * 16),
        source_name=name,
        software=None,
        role=role,
        server=None,
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=0,
    )


@pytest.mark.asyncio
async def test_the_sources_of_each_tracked_download_the_client_lists_are_recorded() -> None:
    # Stage 4, D8: the untracked C is not the crawler's, and each read_at precedes its read.
    fake_time = FakeTime()
    start = fake_time.wall.now()
    readings: dict[str, tuple[SourceReading, ...]] = {
        HASH_A: (_reading("peer A"),),
        HASH_B: (_reading("peer B", role=None),),
    }
    listed = (status(HASH_A), status(HASH_C), status(HASH_B))
    client = FakeDownloadClient(listed=[listed])
    source_client = FakeSourceClient(readings=readings, fake_time=fake_time)
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_A] = DownloadState.DOWNLOADING
    tracked_download_store.states[HASH_B] = DownloadState.QUEUED
    sources = FakeSourceObservationStore()
    watcher = _source_watcher(
        client=client,
        source_client=source_client,
        tracked_download_store=tracked_download_store,
        sources=sources,
        fake_time=fake_time,
    )
    await watcher.run_once()
    assert source_client.source_reads == [HASH_A, HASH_B]
    assert sources.recorded == [
        SourceObservation(
            file=key(HASH_A),
            reading=readings[HASH_A][0],
            role=SourceRole.QUEUED,
            observed_at=start,
            node_id=NODE_ID,
        ),
        SourceObservation(
            file=key(HASH_B),
            reading=readings[HASH_B][0],
            role=SourceRole.UNDETERMINED,
            observed_at=start + timedelta(seconds=1),
            node_id=NODE_ID,
        ),
    ]


@pytest.mark.asyncio
async def test_a_passing_reading_carries_its_latest_observed_role_from_the_window_before_it() -> (
    None
):
    # The window spans three times between reads (2026-10-13-append-only-source-points.md, D4).
    fake_time = FakeTime()
    start = fake_time.wall.now()
    passing = _reading("peer", role=None)
    readings: dict[str, tuple[SourceReading, ...]] = {HASH_A: (_reading("peer"), passing)}
    sources = FakeSourceObservationStore(
        latest=LatestSourceObservation(
            role=SourceRole.SENDING, observed_at=start, session_received_bytes=0
        )
    )
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)]),
        source_client=FakeSourceClient(readings=readings),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
        fake_time=fake_time,
        time_between_source_reads=timedelta(minutes=5),
    )
    await watcher.run_once()
    assert sources.latest_asked == [(HASH_A, passing, start - timedelta(minutes=15), start)]
    assert [source_observation.role for source_observation in sources.recorded] == [
        SourceRole.QUEUED
    ] * 2


@pytest.mark.asyncio
async def test_a_reading_with_neither_source_nor_name_is_dropped() -> None:
    # Nothing could tell it from the next one (2026-10-13-append-only-source-points.md, D4).
    nameless = SourceReading(
        source=None,
        source_name=None,
        software=None,
        role=None,
        server=None,
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=0,
    )
    readings: dict[str, tuple[SourceReading, ...]] = {HASH_A: (nameless, _reading("peer"))}
    sources = FakeSourceObservationStore()
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)]),
        source_client=FakeSourceClient(readings=readings),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
    )
    await watcher.run_once()
    assert sources.latest_asked == []
    assert [source_observation.reading for source_observation in sources.recorded] == [
        _reading("peer")
    ]


@pytest.mark.asyncio
async def test_a_download_the_client_reports_completed_is_not_read() -> None:
    client = FakeDownloadClient(listed=[(status(HASH_A, completed=True), status(HASH_B))])
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_A] = DownloadState.DOWNLOADING
    tracked_download_store.states[HASH_B] = DownloadState.DOWNLOADING
    source_client = FakeSourceClient()
    await _source_watcher(
        client=client,
        source_client=source_client,
        tracked_download_store=tracked_download_store,
    ).run_once()
    assert source_client.source_reads == [HASH_B]


@pytest.mark.asyncio
async def test_a_store_failure_on_one_download_skips_its_sources_only() -> None:
    client = FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B))])
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_A] = DownloadState.DOWNLOADING
    tracked_download_store.states[HASH_B] = DownloadState.DOWNLOADING
    sources = FakeSourceObservationStore(fail_for={HASH_A})
    source_client = FakeSourceClient(readings={HASH_A: (_reading("a"),), HASH_B: (_reading("b"),)})
    await _source_watcher(
        client=client,
        source_client=source_client,
        tracked_download_store=tracked_download_store,
        sources=sources,
    ).run_once()
    assert [source_observation.file.native_id for source_observation in sources.recorded] == [
        HASH_B
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", _UNAVAILABLE, ids=["unreachable", "rejected"])
async def test_a_client_unavailable_listing_its_downloads_reads_no_source(
    failure: Exception,
) -> None:
    source_client, logger = FakeSourceClient(), FakeLogger()
    await _source_watcher(
        client=FakeDownloadClient(list_failures=[failure]),
        source_client=source_client,
        tracked_download_store=_tracking(HASH_A),
        logger=logger,
    ).run_once()  # does not raise
    assert source_client.source_reads == []
    assert logger.lines == [
        LoggedLine(
            level="warning",
            message=f"download daemon unreachable ({failure}): sources skipped, retry",
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", _UNAVAILABLE, ids=["unreachable", "rejected"])
async def test_a_client_unavailable_reading_sources_ends_the_iteration(failure: Exception) -> None:
    # The first download's read fails: the second download's is not tried.
    source_client = FakeSourceClient(source_failures=[failure])
    sources, logger = FakeSourceObservationStore(), FakeLogger()
    await _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B))]),
        source_client=source_client,
        tracked_download_store=_tracking(HASH_A, HASH_B),
        sources=sources,
        logger=logger,
    ).run_once()  # does not raise
    assert source_client.source_reads == [HASH_A]
    assert sources.recorded == []
    assert logger.lines == [
        LoggedLine(
            level="warning",
            message=f"download daemon unreachable ({failure}): sources skipped, retry",
        )
    ]


@pytest.mark.asyncio
async def test_a_store_failure_reading_the_tracked_downloads_raises_for_the_supervisor_to_log() -> (
    None
):
    source_client, logger = FakeSourceClient(), FakeLogger()
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)]),
        source_client=source_client,
        tracked_download_store=FakeTrackedDownloadStore(fail_tracked_states=True),
        logger=logger,
    )
    with pytest.raises(StoreError, match="read_tracked_states failed"):  # the supervisor logs it
        await watcher.run_once()
    assert source_client.source_reads == []
    assert logger.lines == []


async def _take_iterations(watcher: SourceWatcher, *, iterations: int) -> None:
    for _ in range(iterations):
        await watcher.wait_for_next_iteration()
        await watcher.run_once()


@pytest.mark.asyncio
async def test_the_first_iteration_waits_nothing() -> None:
    fake_time = FakeTime()
    await _source_watcher(
        client=FakeDownloadClient(), tracked_download_store=_tracking(), fake_time=fake_time
    ).wait_for_next_iteration()
    assert fake_time.sleeps == []


@pytest.mark.asyncio
async def test_iterations_start_the_interval_apart_whatever_each_one_lasts() -> None:
    # Each read takes a second, and the next iteration still starts 300 s after this one started.
    fake_time = FakeTime()
    start = fake_time.wall.now()
    sources = FakeSourceObservationStore()
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)] * 3),
        source_client=FakeSourceClient(readings={HASH_A: (_reading("peer"),)}, fake_time=fake_time),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
        fake_time=fake_time,
        sources_interval=timedelta(seconds=300),
    )
    await _take_iterations(watcher, iterations=3)
    assert [source_observation.observed_at for source_observation in sources.recorded] == [
        start,
        start + timedelta(seconds=300),
        start + timedelta(seconds=600),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("list_failures", "source_failures"),
    [([ClientUnreachableError("daemon down")], []), ([], [ClientUnreachableError("daemon down")])],
    ids=["listing-the-downloads", "reading-the-sources"],
)
async def test_a_failed_read_is_tried_again_a_full_interval_after_it_started(
    *, list_failures: list[Exception], source_failures: list[Exception]
) -> None:
    fake_time = FakeTime()
    start = fake_time.wall.now()
    sources = FakeSourceObservationStore()
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)] * 2, list_failures=list_failures),
        source_client=FakeSourceClient(
            readings={HASH_A: (_reading("peer"),)},
            source_failures=source_failures,
            fake_time=fake_time,
        ),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
        fake_time=fake_time,
        sources_interval=timedelta(seconds=300),
    )
    await _take_iterations(watcher, iterations=2)
    assert [source_observation.observed_at for source_observation in sources.recorded] == [
        start + timedelta(seconds=300)
    ]


@pytest.mark.asyncio
async def test_an_iteration_that_raised_still_waits_the_interval_from_its_start() -> None:
    fake_time = FakeTime()
    watcher = _source_watcher(
        client=FakeDownloadClient(list_failures=[RuntimeError("a bug")]),
        tracked_download_store=_tracking(HASH_A),
        fake_time=fake_time,
        sources_interval=timedelta(seconds=300),
    )
    with pytest.raises(RuntimeError, match="a bug"):
        await watcher.run_once()
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == [timedelta(seconds=300)]


@pytest.mark.asyncio
async def test_an_interval_already_past_the_latest_iterations_start_starts_the_next_at_once() -> (
    None
):
    fake_time = FakeTime()
    watcher = _source_watcher(
        client=FakeDownloadClient(),
        tracked_download_store=_tracking(),
        fake_time=fake_time,
        sources_interval=timedelta(seconds=300),
    )
    await watcher.run_once()
    fake_time.advance(timedelta(seconds=400))
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == []


@pytest.mark.asyncio
async def test_a_wall_clock_step_back_delays_no_iteration() -> None:
    fake_time = FakeTime()
    watcher = _source_watcher(
        client=FakeDownloadClient(),
        tracked_download_store=_tracking(),
        fake_time=fake_time,
        sources_interval=timedelta(seconds=300),
    )
    await watcher.run_once()
    fake_time.step_wall(timedelta(hours=-1))
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == [timedelta(seconds=300)]


_PEER, _OTHER_PEER = (
    SourceKey(network=Network.ED2K, native_id="1f2e3d4c" * 4),
    SourceKey(network=Network.ED2K, native_id="c" * 32),
)


def _read(
    source: SourceKey | None, *, source_name: str | None, role: SourceRole = SourceRole.QUEUED
) -> SourceReading:
    return SourceReading(
        source=source,
        source_name=source_name,
        software=None,
        role=role,
        server=None,
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=0,
    )


def _tracking(*hashes: str) -> FakeTrackedDownloadStore:
    tracked_download_store = FakeTrackedDownloadStore()
    for native_id in hashes:
        tracked_download_store.states[native_id] = DownloadState.DOWNLOADING
    return tracked_download_store


@pytest.mark.asyncio
async def test_a_source_useful_on_two_files_in_one_round_is_new_once() -> None:
    # Stage 4, D9: the first file's event, named after its decision and best name.
    queued = (_read(_PEER, source_name="AnimuseeFMR"),)
    source_client = FakeSourceClient(readings={HASH_A: queued, HASH_B: queued})
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        best={HASH_A: observation(HASH_A, filename="Keroro 062.avi", size_bytes=1)}
    )
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B))])
    watcher = _source_watcher(
        client=client,
        source_client=source_client,
        tracked_download_store=_tracking(HASH_A, HASH_B),
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        event_dispatcher=dispatch,
    )
    await watcher.run_once()
    assert dispatch.events == [
        _alert(
            _PEER,
            native_id=HASH_A,
            source_name="AnimuseeFMR",
            absent_for=None,
            filename="Keroro 062.avi",
            target_titles=(TargetTitle(target_id=TargetId("062A"), title="t"),),
        )
    ]


@pytest.mark.asyncio
async def test_nothing_is_awaited_between_a_source_s_observations_and_its_alert() -> None:
    # The observations are written before the alert: the next round reads them as earlier ones, no
    # alert.
    source_client = FakeSourceClient(readings={HASH_A: (_read(_PEER, source_name="AnimuseeFMR"),)})
    dispatch = FakeEventDispatcher()
    watcher = _source_watcher(
        client=FakeDownloadClient(listed=[(status(HASH_A),)]),
        source_client=source_client,
        tracked_download_store=_tracking(HASH_A),
        event_dispatcher=dispatch,
    )
    dispatch.watch_for_a_suspension()

    await watcher.run_once()

    assert dispatch.suspended_before_each_event == [False]


@pytest.mark.asyncio
async def test_a_source_useful_again_after_the_threshold_reappears() -> None:
    # Each file asks the history before the round's start, not before its own read.
    fake_time = FakeTime()
    start = fake_time.wall.now()
    history: dict[SourceKey, tuple[LatestSourceObservation, ...]] = {
        _PEER: (
            LatestSourceObservation(
                role=SourceRole.QUEUED,
                observed_at=start - timedelta(hours=13),
                session_received_bytes=0,
            ),
        ),
        _OTHER_PEER: (
            LatestSourceObservation(
                role=SourceRole.QUEUED,
                observed_at=start - timedelta(seconds=30),
                session_received_bytes=0,
            ),
        ),
    }
    readings: dict[str, tuple[SourceReading, ...]] = {
        HASH_A: (_read(_OTHER_PEER, source_name=None),),
        HASH_B: (_read(_PEER, source_name="AnimuseeFMR", role=SourceRole.SENDING),),
    }
    sources = FakeSourceObservationStore(history=history)
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.record_queued(
        key(HASH_B), target_id=TargetId("063A"), queued_at=start
    )  # queued for it, no decision left
    tracked_download_store.states.update(
        {HASH_A: DownloadState.DOWNLOADING, HASH_B: DownloadState.DOWNLOADING}
    )
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B))])
    watcher = _source_watcher(
        client=client,
        source_client=FakeSourceClient(readings=readings, fake_time=fake_time),
        tracked_download_store=tracked_download_store,
        sources=sources,
        event_dispatcher=dispatch,
        fake_time=fake_time,
    )
    await watcher.run_once()
    assert sources.asked == [(_OTHER_PEER, start), (_PEER, start)]
    assert sources.node_ids == {
        NODE_ID
    }  # the round writes and reads the watcher's node's observations
    assert dispatch.events == [
        _alert(
            _PEER,
            native_id=HASH_B,
            source_name="AnimuseeFMR",
            absent_for=timedelta(hours=13),
            filename=HASH_B,
            target_titles=(TargetTitle(target_id=TargetId("063A"), title="t2"),),
        )
    ]


@pytest.mark.asyncio
async def test_a_reading_without_a_source_id_raises_nothing() -> None:
    sources = FakeSourceObservationStore()
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A),)])
    watcher = _source_watcher(
        client=client,
        source_client=FakeSourceClient(readings={HASH_A: (_read(None, source_name="peer"),)}),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
        event_dispatcher=dispatch,
    )
    await watcher.run_once()
    assert sources.asked == []
    assert dispatch.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "readings",
    [
        (),
        (_read(None, source_name="peer"),),
        (_read(_PEER, source_name="peer", role=SourceRole.NOTHING_NEW),),
    ],
    ids=["none", "no-source-id", "not-useful"],
)
async def test_a_round_without_a_useful_reading_with_a_source_id_never_asks_for_the_baseline(
    readings: tuple[SourceReading, ...],
) -> None:
    sources = FakeSourceObservationStore()
    client = FakeDownloadClient(listed=[(status(HASH_A),)])
    watcher = _source_watcher(
        client=client,
        source_client=FakeSourceClient(readings={HASH_A: readings}),
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
    )
    await watcher.run_once()
    assert sources.baselines == []


@pytest.mark.asyncio
async def test_the_baseline_is_asked_once_per_round_against_its_start() -> None:
    fake_time = FakeTime()
    start = fake_time.wall.now()
    readings: dict[str, tuple[SourceReading, ...]] = {
        HASH_A: (_read(None, source_name="peer"),),
        HASH_B: (_read(_PEER, source_name="AnimuseeFMR"),),
        HASH_C: (_read(_OTHER_PEER, source_name=None, role=SourceRole.SENDING),),
    }
    sources = FakeSourceObservationStore()
    client = FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B), status(HASH_C))])
    watcher = _source_watcher(
        client=client,
        source_client=FakeSourceClient(readings=readings, fake_time=fake_time),
        tracked_download_store=_tracking(HASH_A, HASH_B, HASH_C),
        sources=sources,
        fake_time=fake_time,
    )
    await watcher.run_once()
    assert sources.baselines == [start]


@pytest.mark.asyncio
async def test_a_store_failure_asking_the_baseline_skips_that_downloads_alerts_only() -> None:
    queued = (_read(_PEER, source_name="AnimuseeFMR"),)
    sources = FakeSourceObservationStore(baseline_failures=1)
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A), status(HASH_B))])
    watcher = _source_watcher(
        client=client,
        source_client=FakeSourceClient(readings={HASH_A: queued, HASH_B: queued}),
        tracked_download_store=_tracking(HASH_A, HASH_B),
        sources=sources,
        event_dispatcher=dispatch,
    )
    await watcher.run_once()
    assert [source_observation.file.native_id for source_observation in sources.recorded] == [
        HASH_A,
        HASH_B,
    ]
    assert len(sources.baselines) == 2
    assert dispatch.events == [
        _alert(_PEER, native_id=HASH_B, source_name="AnimuseeFMR", absent_for=None, filename=HASH_B)
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("order", [(HASH_A, HASH_B), (HASH_B, HASH_A)], ids=["a-first", "b-first"])
async def test_the_first_recording_round_is_a_baseline(
    *, tmp_path: Path, order: tuple[str, str]
) -> None:
    # On a real catalog: two queued sources in the node's first round, a third in the next.
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        for native_id in order:
            insert_file(catalog, native_id=native_id)
        readings: dict[str, tuple[SourceReading, ...]] = {
            HASH_A: (_peer(_PEER),),
            HASH_B: (_peer(_OTHER_PEER),),
        }
        fake_time = FakeTime()
        rounds = [tuple(status(h) for h in order)] * 2
        client = FakeDownloadClient(listed=rounds)
        dispatch = FakeEventDispatcher()
        watcher = _source_watcher(
            client=client,
            source_client=FakeSourceClient(readings=readings, fake_time=fake_time),
            tracked_download_store=_tracking(HASH_A, HASH_B),
            sources=SqliteSourceObservationStore(catalog),
            event_dispatcher=dispatch,
            fake_time=fake_time,
        )
        await watcher.run_once()
        assert dispatch.events == []
        assert source_variant_node_ids(catalog) == {NODE_ID}
        fake_time.advance(timedelta(seconds=30))
        third = SourceKey(network=Network.ED2K, native_id="d" * 32)
        readings[HASH_A] = (_peer(_PEER), _peer(third))
        await watcher.run_once()
        assert dispatch.events == [
            _alert(third, native_id=HASH_A, source_name="peer", absent_for=None, filename=HASH_A)
        ]


def _peer(key: SourceKey, *, role: SourceRole = SourceRole.QUEUED) -> SourceReading:
    return SourceReading(
        source=key,
        source_name="peer",
        software=None,
        role=role,
        server=None,
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=0,
    )


@pytest.fixture
def real_catalog(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        insert_file(catalog, native_id=HASH_A)
        yield catalog


def _real_watcher(
    catalog: sqlite3.Connection,
    *,
    client: FakeDownloadClient,
    source_client: FakeSourceClient,
    event_dispatcher: FakeEventDispatcher,
    fake_time: FakeTime,
) -> SourceWatcher:
    """``HASH_A`` tracked, its sources written to a real catalog."""
    sources = SqliteSourceObservationStore(catalog)
    return _source_watcher(
        client=client,
        source_client=source_client,
        tracked_download_store=_tracking(HASH_A),
        sources=sources,
        event_dispatcher=event_dispatcher,
        fake_time=fake_time,
    )


def _alert(
    source: SourceKey,
    *,
    native_id: str,
    source_name: str,
    absent_for: timedelta | None,
    filename: str,
    target_titles: tuple[TargetTitle, ...] = (),
) -> SourceFirstUseful | SourceReappeared:
    """The watcher's node's alert on the file of ``native_id``: a first useful source, or one
    ``absent_for`` that long."""
    if absent_for is None:
        return SourceFirstUseful(
            source=source,
            source_name=source_name,
            file=key(native_id),
            filename=filename,
            target_titles=target_titles,
            node_id=NODE_ID,
        )
    return SourceReappeared(
        source=source,
        source_name=source_name,
        file=key(native_id),
        filename=filename,
        target_titles=target_titles,
        absent_for_seconds=absent_for.total_seconds(),
        node_id=NODE_ID,
    )


@pytest.mark.asyncio
async def test_a_source_useful_at_three_consecutive_reads_is_new_once(
    real_catalog: sqlite3.Connection,
) -> None:
    # From its second read on, its earlier useful observation is recent: no event (D5).
    readings: dict[str, tuple[SourceReading, ...]] = {HASH_A: (_peer(_OTHER_PEER),)}
    fake_time, dispatch = FakeTime(), FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A),)] * 4)
    source_client = FakeSourceClient(readings=readings, fake_time=fake_time)
    watcher = _real_watcher(
        real_catalog,
        client=client,
        source_client=source_client,
        event_dispatcher=dispatch,
        fake_time=fake_time,
    )
    await watcher.run_once()  # the node's first round, a baseline
    readings[HASH_A] = (_peer(_OTHER_PEER), _peer(_PEER))
    for _ in range(3):
        fake_time.advance(timedelta(seconds=30))
        await watcher.run_once()
    assert dispatch.events == [
        _alert(_PEER, native_id=HASH_A, source_name="peer", absent_for=None, filename=HASH_A)
    ]


@pytest.mark.asyncio
async def test_a_source_back_after_13_hours_through_an_undetermined_read_reappears(
    real_catalog: sqlite3.Connection,
) -> None:
    # An unknown observation does not end an absence (stage 4, D9).
    readings: dict[str, tuple[SourceReading, ...]] = {HASH_A: (_peer(_PEER),)}
    fake_time, dispatch = FakeTime(), FakeEventDispatcher()
    client = FakeDownloadClient(listed=[(status(HASH_A),)] * 3)
    source_client = FakeSourceClient(readings=readings, fake_time=fake_time)
    watcher = _real_watcher(
        real_catalog,
        client=client,
        source_client=source_client,
        event_dispatcher=dispatch,
        fake_time=fake_time,
    )
    await watcher.run_once()
    fake_time.advance(timedelta(hours=13))
    readings[HASH_A] = (_peer(_PEER, role=SourceRole.UNDETERMINED),)
    await watcher.run_once()
    fake_time.advance(timedelta(seconds=30))
    readings[HASH_A] = (_peer(_PEER),)
    await watcher.run_once()
    # The third round starts 13 h 30 s after the first, plus the 1 s each earlier read took.
    assert dispatch.events == [
        _alert(
            _PEER,
            native_id=HASH_A,
            source_name="peer",
            absent_for=timedelta(hours=13, seconds=32),
            filename=HASH_A,
        )
    ]


def test_source_tracking_is_named_after_its_client() -> None:
    watcher = _source_watcher(
        client=FakeDownloadClient(), tracked_download_store=FakeTrackedDownloadStore()
    )
    assert str(watcher) == "source tracking amuled"
