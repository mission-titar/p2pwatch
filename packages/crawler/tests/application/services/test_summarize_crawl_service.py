"""``SummarizeCrawlService``: the dashboard's clients, node and target coverage, in one read."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.application.ports.driving.summarize_crawl_use_case import ClientSummary, CrawlSummary
from p2pwatch.application.services.summarize_crawl_service import SummarizeCrawlService
from p2pwatch.domain.coverage import TargetCoverage, TargetCoverageStatus
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import NodeState
from p2pwatch.domain.status_reading import StatusReading
from tests.fakes.adapters.driven.fake_coverage_reader import FakeCoverageReader
from tests.fakes.adapters.driven.fake_node_state_reader import FakeNodeStateReader
from tests.fakes.adapters.driven.fake_time import FakeTime

_NODE_STATE = NodeState(
    node_id=NodeId("node-1"), created_at=None, downloads=(), backoff_state_by_key={}
)
_READING = StatusReading(read_at=datetime(2026, 10, 14, tzinfo=UTC), status=None)


def _summarize(
    *,
    target_ids: tuple[TargetId, ...] = (),
    tiers_by_target: Mapping[TargetId, tuple[DecisionTier, ...]] | None = None,
    status_reading_store: InMemoryStatusReadingStore | None = None,
    fake_time: FakeTime | None = None,
    status_interval: timedelta = timedelta(minutes=1),
) -> CrawlSummary:
    return SummarizeCrawlService(
        target_ids=target_ids,
        coverage_reader=FakeCoverageReader(tiers_by_target or {}),
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        status_reading_reader=status_reading_store or InMemoryStatusReadingStore(()),
        monotonic_clock=(fake_time or FakeTime()).monotonic,
        status_interval=status_interval,
    ).summarize_crawl()


def test_each_configured_target_has_its_coverage_in_their_order() -> None:
    summary = _summarize(
        target_ids=(TargetId("062B"), TargetId("062A")),
        tiers_by_target={
            TargetId("062A"): (DecisionTier.DOWNLOAD,),
            TargetId("999Z"): (DecisionTier.NOTIFY,),
        },
    )

    assert summary.target_coverages == (
        TargetCoverage(
            target_id=TargetId("062B"),
            status=TargetCoverageStatus.NONE,
            best_tier=None,
            file_count=0,
        ),
        TargetCoverage(
            target_id=TargetId("062A"),
            status=TargetCoverageStatus.FOUND,
            best_tier=DecisionTier.DOWNLOAD,
            file_count=1,
        ),
    )


def test_the_summary_holds_the_node_state() -> None:
    assert _summarize().node_state == _NODE_STATE


def test_a_reading_is_fresh_for_two_status_intervals() -> None:
    fake_time = FakeTime()
    published_at = fake_time.monotonic.now()
    fake_time.advance(timedelta(seconds=4))
    status_reading_store = InMemoryStatusReadingStore(
        (ClientName("never"), ClientName("fresh"), ClientName("stale"))
    )
    status_reading_store.set_reading(
        ClientName("fresh"), reading=_READING, published_at=published_at
    )
    status_reading_store.set_reading(
        ClientName("stale"),
        reading=_READING,
        published_at=published_at - timedelta(microseconds=1),
    )

    summary = _summarize(
        status_reading_store=status_reading_store,
        fake_time=fake_time,
        status_interval=timedelta(seconds=2),
    )

    assert summary.client_summaries == (
        ClientSummary(client_name=ClientName("never"), reading=None, is_fresh=False),
        ClientSummary(client_name=ClientName("fresh"), reading=_READING, is_fresh=True),
        ClientSummary(client_name=ClientName("stale"), reading=_READING, is_fresh=False),
    )
