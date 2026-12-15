"""Queues the download decisions the node does not track yet."""

from collections.abc import Sequence
from pathlib import PurePath

from p2pwatch.application.ports.driven.decision_reader import DecisionReader
from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.observation_reader import ObservationReader
from p2pwatch.application.ports.driven.tracked_download_reader import TrackedDownloadReader
from p2pwatch.application.ports.driven.tracked_download_writer import TrackedDownloadWriter
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.download_tracker import DownloadTracker
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.domain.download.disk_space import DISK_SPACE_LOW
from p2pwatch.domain.download.policy import DownloadVerdict, decide_download
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.observability.events import DownloadQueued, FreeSpaceSampled


def _target_status(targets: Sequence[TargetSegment], *, target_id: TargetId) -> str:
    """Target status (lookup ``target_id → status``); ``complete`` by default if the target
    has vanished from the config (conservative: do not download for an unknown target)."""
    for target in targets:
        if target.target_id == target_id:
            return target.status
    return "complete"


class DownloadDecider:
    """Queues each download decision the disk floor admits or the client already lists, and records
    at each free-space reading whether the disk is under its floor."""

    def __init__(
        self,
        *,
        free_space_meter: FreeSpaceMeter,
        output_directory: PurePath,
        min_free_bytes: int,
        decision_reader: DecisionReader,
        observation_reader: ObservationReader,
        tracked_download_writer: TrackedDownloadWriter,
        tracked_download_reader: TrackedDownloadReader,
        targets: Sequence[TargetSegment],
        download_tracker: DownloadTracker,
        wall_clock: WallClock,
        event_dispatcher: EventDispatcher,
        node_health: NodeHealth,
        download_disk_dependency: ExternalDependency,
        logger: Logger,
    ) -> None:
        self._free_space_meter = free_space_meter
        self._output_directory = output_directory
        self._min_free_bytes = min_free_bytes
        self._decision_reader = decision_reader
        self._observation_reader = observation_reader
        self._tracked_download_writer = tracked_download_writer
        self._tracked_download_reader = tracked_download_reader
        self._targets = targets
        self._download_tracker = download_tracker
        self._wall_clock = wall_clock
        self._event_dispatcher = event_dispatcher
        self._node_health = node_health
        self._download_disk_dependency = download_disk_dependency
        self._logger = logger

    def queue_new_candidates(
        self, outstanding_bytes: int, *, listed_files: frozenset[FileKey]
    ) -> None:
        """Replays tier=download decisions missing from ``downloads``.

        ``outstanding_bytes`` is what the client still has to transfer, measured from the cycle's
        snapshot; ``free_bytes`` is read once here. Both are MEASURED, never declared. A candidate
        among ``listed_files``, such as an abandoned download retried, escapes the disk floor.
        """
        free_bytes = self._free_space_meter.free_bytes(self._output_directory)
        self._event_dispatcher.dispatch(FreeSpaceSampled(free_bytes=free_bytes))
        self._node_health.record(
            on=self._download_disk_dependency,
            rule=DISK_SPACE_LOW,
            detected=free_bytes < self._min_free_bytes,
        )
        for candidate in self._decision_reader.read_download_candidates():
            if self._tracked_download_reader.is_tracked(candidate.file):
                continue
            observation = self._observation_reader.read_latest_observation(candidate.file)
            if observation is None:
                self._logger.warning(
                    "candidate file=%s without observation: link impossible, skipped",
                    candidate.file.native_id,
                )
                continue
            size_bytes = observation.reported_file.size_bytes
            listed = candidate.file in listed_files
            verdict = decide_download(
                tier=DecisionTier.DOWNLOAD,
                target_status=_target_status(self._targets, target_id=candidate.target_id),
                already_tracked=False,
                already_listed=listed,
                free_bytes=free_bytes,
                outstanding_bytes=outstanding_bytes,
                size_bytes=size_bytes,
                min_free_bytes=self._min_free_bytes,
            )
            if verdict is not DownloadVerdict.DOWNLOAD:
                self._logger.info(
                    "candidate file=%s → %s (skipped/deferred)",
                    candidate.file.native_id,
                    verdict.value,
                )
                continue
            # record_queued ONLY here (sync DB write); start_unlisted sends it (network I/O): the
            # write precedes the network, and a start that raises leaves it 'queued' for next round.
            self._tracked_download_writer.record_queued(
                candidate.file,
                target_id=candidate.target_id,
                queued_at=self._wall_clock.now(),
            )
            self._download_tracker.reset_loss_deadline(candidate.file)
            if not listed:  # else its remaining bytes are counted already
                outstanding_bytes += size_bytes
            self._logger.info("candidate file=%s queued for download", candidate.file.native_id)
            self._event_dispatcher.dispatch(DownloadQueued(target_id=candidate.target_id))
