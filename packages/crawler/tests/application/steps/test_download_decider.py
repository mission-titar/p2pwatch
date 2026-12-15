import pytest

from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.states import DownloadState
from p2pwatch.domain.identifiers import ClientName
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.observability.events import (
    DiskSpaceLowAlert,
    DiskSpaceLowAlertEnded,
    DownloadQueued,
    FreeSpaceSampled,
)
from tests.fakes.adapters.driven.fake_decision_reader import FakeDecisionReader
from tests.fakes.adapters.driven.fake_download_client import FakeDownloadClient
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_free_space_meter import FakeFreeSpaceMeter
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_observation_reader import FakeObservationReader
from tests.fakes.adapters.driven.fake_tracked_download_store import FakeTrackedDownloadStore
from tests.support.application.steps.download_cycle import (
    HASH_A,
    HASH_B,
    NODE_ID,
    OUTPUT_DIRECTORY,
    build_cycle,
    candidate,
    key,
    observation,
    started,
    status,
)


@pytest.mark.asyncio
async def test_new_candidate_is_queued_and_link_added() -> None:
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="Keroro.avi", size_bytes=100)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
    )
    await cycle.run_once()
    assert tracked_download_store.states[HASH_A] is DownloadState.QUEUED
    assert client.started == [
        DownloadRequest(file=key(HASH_A), filename="Keroro.avi", size_bytes=100)
    ]


@pytest.mark.asyncio
async def test_already_downloaded_candidate_is_deduped() -> None:
    client = FakeDownloadClient(listed=[(status(HASH_A),)])
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_A] = DownloadState.DOWNLOADING  # already known
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="x", size_bytes=1)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
    )
    await cycle.run_once()
    assert client.started == []  # dedup: no new link


@pytest.mark.asyncio
async def test_two_segment_candidates_same_hash_dedup_to_one_download() -> None:
    # spec §8: a whole-episode file yields BOTH (hash,062A) and (hash,062B) in
    # read_download_candidates; is_tracked(hash) dedups them to ONE physical download.
    #
    # Both targets are DOWNLOAD-eligible ("lost", not "complete") so the ONLY thing that
    # can collapse the two candidates is the `is_tracked(hash)` guard in
    # queue_new_candidates, never `_target_status` falling back to its "complete"
    # default for an absent target (that would be an unrelated skip path, spec §6).
    targets = (
        TargetSegment(
            season=2, seasonal_number=11, absolute_number=62, letter="A", title="t", status="lost"
        ),
        TargetSegment(
            season=2, seasonal_number=12, absolute_number=62, letter="B", title="t", status="lost"
        ),
    )
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(
            candidate(HASH_A, target_id=TargetId("062A")),
            candidate(HASH_A, target_id=TargetId("062B")),
        )
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="Keroro 062.avi", size_bytes=100)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        event_dispatcher=dispatch,
        targets=targets,
    )
    await cycle.run_once()
    assert list(tracked_download_store.states) == [HASH_A]
    assert tracked_download_store.states[HASH_A] is DownloadState.QUEUED
    assert started(client) == [HASH_A]
    # Load-bearing assertion: exactly ONE DownloadQueued event. queue_new_candidates
    # dispatches one per NON-skipped candidate (download_decider.py, end of the loop body);
    # both candidates are policy-eligible here, so a SECOND event would only appear if the
    # `is_tracked` continue-guard were removed, unlike the hash-keyed dict observables
    # above (states/started), which stay collapsed regardless.
    assert dispatch.events == [
        FreeSpaceSampled(free_bytes=1_000_000),
        DownloadQueued(target_id=TargetId("062A")),
    ]


@pytest.mark.asyncio
async def test_a_candidate_that_would_break_the_disk_floor_defers() -> None:
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="x", size_bytes=500)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        free=1_000,
        min_free=600,  # 1000 - 500 < 600 → defers
    )
    await cycle.run_once()
    assert client.started == []
    assert HASH_A not in tracked_download_store.states


@pytest.mark.asyncio
async def test_outstanding_queue_bytes_are_charged_against_the_floor() -> None:
    # Free space alone would admit this candidate; the 900 bytes amuled still has to fetch
    # for a download already running is what refuses it.
    client = FakeDownloadClient(listed=[(status(HASH_B, done=100, total=1000),)])
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_B] = DownloadState.DOWNLOADING
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="x", size_bytes=200)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        free=1_000,
        min_free=0,
    )
    await cycle.run_once()
    assert client.started == []
    assert HASH_A not in tracked_download_store.states


@pytest.mark.asyncio
async def test_under_the_floor_a_candidate_the_client_already_lists_is_queued_alone() -> None:
    # 150 free, 90 still coming for A: 60 under a floor of 100, before any candidate.
    client = FakeDownloadClient(listed=[(status(HASH_A, done=10, total=100),)])
    tracked_download_store = FakeTrackedDownloadStore()
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=FakeDecisionReader(
            candidates=(
                candidate(HASH_A, target_id=TargetId("062A")),
                candidate(HASH_B, target_id=TargetId("062A")),
            )
        ),
        observation_reader=FakeObservationReader(
            observations={
                HASH_A: observation(HASH_A, filename="a", size_bytes=100),
                HASH_B: observation(HASH_B, filename="b", size_bytes=1),
            }
        ),
        free=150,
        min_free=100,
    )

    await cycle.run_once()

    assert tracked_download_store.states == {HASH_A: DownloadState.QUEUED}
    assert started(client) == []


@pytest.mark.asyncio
async def test_a_candidate_the_client_already_lists_is_charged_its_remaining_bytes_alone() -> None:
    # 150 free, 90 left of A's 100: 60 for B, which A charged its 100 again would leave without.
    client = FakeDownloadClient(listed=[(status(HASH_A, done=10, total=100),)])
    tracked_download_store = FakeTrackedDownloadStore()
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=FakeDecisionReader(
            candidates=(
                candidate(HASH_A, target_id=TargetId("062A")),
                candidate(HASH_B, target_id=TargetId("062A")),
            )
        ),
        observation_reader=FakeObservationReader(
            observations={
                HASH_A: observation(HASH_A, filename="a", size_bytes=100),
                HASH_B: observation(HASH_B, filename="b", size_bytes=60),
            }
        ),
        free=150,
        min_free=0,
    )

    await cycle.run_once()

    assert tracked_download_store.states == {
        HASH_A: DownloadState.QUEUED,
        HASH_B: DownloadState.QUEUED,
    }
    assert started(client) == [HASH_B]


@pytest.mark.asyncio
async def test_a_nascent_queue_entry_commits_nothing() -> None:
    # size_full == 0: amuled does not know the total yet. Charging size_full - size_done would
    # be NEGATIVE and invent free space, so the entry contributes zero and the candidate fits.
    client = FakeDownloadClient(listed=[(status(HASH_B, done=50, total=0),)])
    tracked_download_store = FakeTrackedDownloadStore()
    tracked_download_store.states[HASH_B] = DownloadState.DOWNLOADING
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="x", size_bytes=200)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        free=1_000,
        min_free=800,
    )
    await cycle.run_once()
    assert tracked_download_store.states[HASH_A] is DownloadState.QUEUED


@pytest.mark.asyncio
async def test_candidate_without_observation_is_skipped() -> None:
    # a candidate for which no observation survived (edge case) cannot build a link:
    # we skip it (log), never a crash.
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(observations={})
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
    )
    await cycle.run_once()
    assert client.started == []


@pytest.mark.asyncio
async def test_intra_cycle_floor_accounts_for_links_added_this_cycle() -> None:
    # two candidates of 600 bytes, 1000 free: the 1st passes, the 2nd defers (600 + 600 > 1000).
    # A candidate admitted this cycle is not in amuled's queue yet, so the outstanding term is
    # carried IN MEMORY over the course of the cycle.
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(
            candidate(HASH_A, target_id=TargetId("062A")),
            candidate(HASH_B, target_id=TargetId("062A")),
        )
    )
    observation_reader = FakeObservationReader(
        observations={
            HASH_A: observation(HASH_A, filename="a", size_bytes=600),
            HASH_B: observation(HASH_B, filename="b", size_bytes=600),
        }
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        free=1000,
        min_free=0,
    )
    await cycle.run_once()
    assert len(client.started) == 1  # only one fit above the floor


@pytest.mark.asyncio
async def test_candidate_for_unknown_target_is_treated_as_complete() -> None:
    # _target_status: a candidate whose target_id is ABSENT from TARGETS → "complete"
    # (conservative) → SKIP_COMPLETE policy → no link, hash not enqueued.
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(
            candidate(HASH_A, target_id=TargetId("S9E999Z")),
        )  # ghost target, absent from TARGETS
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="x", size_bytes=1)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
    )
    await cycle.run_once()
    assert client.started == []
    assert HASH_A not in tracked_download_store.states


@pytest.mark.asyncio
async def test_dispatches_download_queued() -> None:
    dispatch = FakeEventDispatcher()
    client = FakeDownloadClient()
    tracked_download_store = FakeTrackedDownloadStore()
    decision_reader = FakeDecisionReader(
        candidates=(candidate(HASH_A, target_id=TargetId("062A")),)
    )
    observation_reader = FakeObservationReader(
        observations={HASH_A: observation(HASH_A, filename="Keroro.avi", size_bytes=100)}
    )
    cycle = build_cycle(
        client=client,
        tracked_download_store=tracked_download_store,
        decision_reader=decision_reader,
        observation_reader=observation_reader,
        event_dispatcher=dispatch,
    )
    await cycle.run_once()
    assert DownloadQueued(target_id=TargetId("062A")) in dispatch.events


@pytest.mark.asyncio
async def test_each_cycle_reports_the_measured_free_space() -> None:
    dispatch = FakeEventDispatcher()
    cycle = build_cycle(
        client=FakeDownloadClient(),
        tracked_download_store=FakeTrackedDownloadStore(),
        free=4_242,
        event_dispatcher=dispatch,
    )
    await cycle.run_once()
    assert dispatch.events == [FreeSpaceSampled(free_bytes=4_242)]


@pytest.mark.asyncio
async def test_each_cycle_measures_the_output_directory() -> None:
    free_space_meter = FakeFreeSpaceMeter(4_242)
    cycle = build_cycle(
        client=FakeDownloadClient(),
        tracked_download_store=FakeTrackedDownloadStore(),
        free_space_meter=free_space_meter,
    )
    await cycle.run_once()
    assert free_space_meter.directories == [OUTPUT_DIRECTORY]


_GIB = 2**30


@pytest.mark.asyncio
async def test_the_disk_alerts_once_per_dip_under_its_floor_and_ends_back_at_it() -> None:
    alerts, health_logger = FakeEventDispatcher(), FakeLogger()
    free_space_meter = FakeFreeSpaceMeter(5 * _GIB)
    cycle = build_cycle(
        client=FakeDownloadClient(),
        tracked_download_store=FakeTrackedDownloadStore(),
        free_space_meter=free_space_meter,
        min_free=10 * _GIB,
        health_logger=health_logger,
        health_event_dispatcher=alerts,
    )
    alerts_per_cycle: list[int] = []
    # Two dips of two low readings, one reading exactly at the floor between them.
    for free in (5 * _GIB, 4 * _GIB, 10 * _GIB, 10 * _GIB - 1, 3 * _GIB):
        free_space_meter.free = free
        before = len(alerts.events)
        await cycle.run_once()
        alerts_per_cycle.append(len(alerts.events) - before)
    assert alerts_per_cycle == [1, 0, 1, 1, 0]
    low = DiskSpaceLowAlert(
        client_name=ClientName("amuled"), min_free_bytes=10 * _GIB, node_id=NODE_ID
    )
    above_again = DiskSpaceLowAlertEnded(client_name=ClientName("amuled"), node_id=NODE_ID)
    assert alerts.events == [low, above_again, low]
    changes = ("healthy to failing", "failing to healthy", "healthy to failing")
    assert health_logger.lines == [
        LoggedLine(
            level="info" if change.endswith("healthy") else "warning",
            message=f"download disk amuled, disk space low: {change}",
        )
        for change in changes
    ]
