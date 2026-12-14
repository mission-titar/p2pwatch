"""``DescribeNodeService``: the node's state, as local.db holds it, and the alerts kept open."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.ports.driving.describe_node_use_case import NodeDescription
from p2pwatch.application.services.describe_node_service import DescribeNodeService
from p2pwatch.domain.download.states import DownloadState
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import NodeState, TrackedDownload
from tests.fakes.adapters.driven.fake_catalog_file_reader import FakeCatalogFileReader
from tests.fakes.adapters.driven.fake_node_state_reader import FakeNodeStateReader
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.node_health import build_node_health
from tests.support.domain.health_alerts import UNREACHABLE, WORK_BUGS

_NODE_STATE = NodeState(
    node_id=NodeId("node-1"),
    created_at=datetime(2026, 6, 1, tzinfo=UTC),
    downloads=(),
    backoff_state_by_key={},
)


def test_describing_the_node_returns_the_state_it_reads() -> None:
    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=InMemoryOpenAlertStore(),
        catalog_file_reader=FakeCatalogFileReader(),
        download_enabled=True,
    ).describe_node()

    assert description == NodeDescription(
        node_state=_NODE_STATE, open_alerts=(), size_bytes_by_file={}, download_enabled=True
    )


def test_describing_the_node_returns_the_alerts_its_health_keeps_open_since_each_opened() -> None:
    fake_time, open_alert_store = FakeTime(), InMemoryOpenAlertStore()
    node_health = build_node_health(open_alert_writer=open_alert_store, wall_clock=fake_time.wall)
    node_health.open_alert(UNREACHABLE.alert)
    fake_time.advance(timedelta(minutes=15))
    node_health.open_alert(WORK_BUGS.alert)

    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=open_alert_store,
        catalog_file_reader=FakeCatalogFileReader(),
        download_enabled=True,
    ).describe_node()

    opened_at = datetime(2026, 6, 12, tzinfo=UTC)
    assert description.open_alerts == (
        OpenAlert(alert=UNREACHABLE.alert, opened_at=opened_at),
        OpenAlert(alert=WORK_BUGS.alert, opened_at=opened_at + timedelta(minutes=15)),
    )


@pytest.mark.parametrize("download_enabled", [True, False], ids=["download-on", "download-off"])
def test_describing_the_node_says_whether_its_download_is_on(download_enabled: bool) -> None:
    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=InMemoryOpenAlertStore(),
        catalog_file_reader=FakeCatalogFileReader(),
        download_enabled=download_enabled,
    ).describe_node()

    assert description.download_enabled is download_enabled


def _tracked(native_id: str) -> TrackedDownload:
    return TrackedDownload(
        file=FileKey(network=Network.ED2K, native_id=native_id),
        target_id=TargetId("062A"),
        state=DownloadState.DOWNLOADING,
        queued_at=datetime(2026, 12, 14, tzinfo=UTC),
        completed_at=None,
        bytes_done=0,
        latest_progress_at=None,
        waiting_reason=None,
        failure_reason=None,
    )


def test_describing_the_node_reads_the_size_of_each_tracked_download_from_the_catalog() -> None:
    sized, unsized = _tracked("a" * 32), _tracked("b" * 32)
    catalog_file_reader = FakeCatalogFileReader(size_bytes_by_file={sized.file: 734_003_200})

    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(replace(_NODE_STATE, downloads=(sized, unsized))),
        open_alert_reader=InMemoryOpenAlertStore(),
        catalog_file_reader=catalog_file_reader,
        download_enabled=True,
    ).describe_node()

    assert description.size_bytes_by_file == {sized.file: 734_003_200}
    assert catalog_file_reader.calls == [("read_file_sizes", {"files": [sized.file, unsized.file]})]
