"""The download disk's health rule: under its floor, no new download starts."""

from p2pwatch.domain.health.external_dependency import ExternalDependency, HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import DiskSpaceLowAlert, DiskSpaceLowAlertEnded

# As the disk alert always did: failing at the first reading under the floor, healthy at the first
# reading at or above it, so each dip alerts once.
DISK_SPACE_LOW = HealthRule(name="disk space low", in_a_row=1)


def download_disk_dependency(
    client_name: ClientName, *, min_free_bytes: int, node_id: NodeId
) -> ExternalDependency:
    """A client's download disk, judged by whether its free space is under the floor: "download
    disk amuled"."""
    alert = HealthAlert(
        when_failing=DiskSpaceLowAlert(
            client_name=client_name, min_free_bytes=min_free_bytes, node_id=node_id
        ),
        when_healthy_again=DiskSpaceLowAlertEnded(client_name=client_name, node_id=node_id),
    )
    return ExternalDependency(
        name=f"download disk {client_name}",
        client_name=client_name,
        rules={DISK_SPACE_LOW: alert},
    )
