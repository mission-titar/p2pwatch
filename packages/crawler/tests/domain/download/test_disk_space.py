from p2pwatch.domain.download.disk_space import DISK_SPACE_LOW, download_disk_dependency
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.health_rule import HealthState
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import DiskSpaceLowAlert, DiskSpaceLowAlertEnded

_AMULED = ClientName("amuled")
_FLOOR = 10 * 2**30
_NODE_ID = NodeId("titar-node-1")


def _changes(*detected: bool) -> list[HealthState | None]:
    """The download disk's new state at each free-space reading, ``None`` for a reading that
    changed nothing."""
    disk = download_disk_dependency(_AMULED, min_free_bytes=_FLOOR, node_id=_NODE_ID)
    transitions = [disk.record(rule=DISK_SPACE_LOW, detected=low) for low in detected]
    return [None if transition is None else transition.current for transition in transitions]


def test_the_disk_fails_at_its_first_low_reading_and_is_healthy_at_its_first_good_one() -> None:
    assert _changes(True, True, False, True) == [
        HealthState.FAILING,
        None,
        HealthState.HEALTHY,
        HealthState.FAILING,
    ]


def test_the_disk_good_at_its_first_reading_changes_nothing() -> None:
    assert _changes(False) == [None]


def test_the_download_disk_is_named_after_its_client() -> None:
    disk = download_disk_dependency(_AMULED, min_free_bytes=_FLOOR, node_id=_NODE_ID)
    assert (disk.name, disk.client_name, disk.channel) == ("download disk amuled", _AMULED, None)


def test_the_disk_alerts_under_its_floor_and_ends_above_it_again() -> None:
    failing = download_disk_dependency(_AMULED, min_free_bytes=_FLOOR, node_id=_NODE_ID).record(
        rule=DISK_SPACE_LOW, detected=True
    )
    assert failing is not None
    assert failing.alert == HealthAlert(
        when_failing=DiskSpaceLowAlert(
            client_name=_AMULED, min_free_bytes=_FLOOR, node_id=_NODE_ID
        ),
        when_healthy_again=DiskSpaceLowAlertEnded(client_name=_AMULED, node_id=_NODE_ID),
    )
