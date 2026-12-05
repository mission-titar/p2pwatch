"""Observability events: PURE business facts (spec Plan E §3-4).

DOMAIN ring (pure). One FROZEN dataclass per salient observable fact; tagged union
``Event``. Business fields ONLY: no notion of log/metric/notification (that is
``policy.plan_observability``'s job).
"""

from dataclasses import dataclass

from p2pwatch.domain.crawler_function import CrawlerFunction
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.file_target_decision import FileTargetDecision
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.notification_service import NotificationService
from p2pwatch.domain.source import SourceKey
from p2pwatch.domain.watched_function import WatchedFunction


@dataclass(kw_only=True, frozen=True)
class SearchExecuted:
    client_name: ClientName
    channel: Channel
    observation_count: int
    skipped_result_count: int  # results the client could not read: a drift of its protocol


@dataclass(kw_only=True, frozen=True)
class ClientUnreachable:
    client_name: ClientName


@dataclass(kw_only=True, frozen=True)
class SearchFailed:
    client_name: ClientName
    channel: Channel


@dataclass(kw_only=True, frozen=True)
class ObservationRecorded:
    client_name: ClientName
    channel: Channel


@dataclass(kw_only=True, frozen=True)
class DecisionChange:
    target_id: TargetId
    title: str
    previous_decision: FileTargetDecision | None  # None for a target never judged
    new_decision: FileTargetDecision


@dataclass(kw_only=True, frozen=True)
class TargetTitle:
    target_id: TargetId
    title: str


@dataclass(kw_only=True, frozen=True)
class DecisionsRecorded:
    # What one evaluation of a file changed in its judgement, all its targets together.
    file: FileKey
    filename: str  # the clean name, the most sourced
    size_bytes: int
    changes: tuple[DecisionChange, ...]
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class DownloadQueued:
    target_id: TargetId


@dataclass(kw_only=True, frozen=True)
class DownloadCompleted:
    file: FileKey
    filename: str  # the clean name, the most sourced
    target_titles: tuple[TargetTitle, ...]  # every download target of the file, none if unknown
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class DownloadRejected:
    # A start the client refused: the download marked failed is never started again.
    client_name: ClientName
    file: FileKey
    filename: str  # as the refused link named it
    reason: str
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ChannelStatusSampled:
    # One status reading of a channel; None is unknown (the client's API did not answer).
    client_name: ClientName
    channel: Channel
    connected: bool | None
    connectable: bool | None


@dataclass(kw_only=True, frozen=True)
class ChannelNotConnectedAlert:
    # A channel off its network for ``degraded_for_seconds``: emitted once until it is back on it.
    client_name: ClientName
    channel: Channel
    degraded_for_seconds: float
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ChannelNotConnectedAlertEnded:
    client_name: ClientName
    channel: Channel
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ChannelSearchesFailedAlert:
    # A channel's network refusing our searches, such as eD2k off its network: once, until accepted.
    client_name: ClientName
    channel: Channel
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ChannelSearchesFailedAlertEnded:
    client_name: ClientName
    channel: Channel
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ClientUnreachableAlert:
    # No answer from the client's API for ``unreachable_for_seconds``: once, until reachable again.
    client_name: ClientName
    unreachable_for_seconds: float
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ClientUnreachableAlertEnded:
    client_name: ClientName
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ClientPasswordRefusedAlert:
    # The client's API refused our password: once, until it accepts it again.
    client_name: ClientName
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ClientPasswordRefusedAlertEnded:
    client_name: ClientName
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class FreeSpaceSampled:
    free_bytes: int  # the download cycle's statvfs on the output directory


@dataclass(kw_only=True, frozen=True)
class DiskSpaceLowAlert:
    # Sent once per dip: when the disk's health rule turns failing, until above its floor again.
    client_name: ClientName
    min_free_bytes: int
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class DiskSpaceLowAlertEnded:
    client_name: ClientName
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class NotificationsNotSaved:
    # The notifications left no longer saved in local.db: once, until saved again.
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class NotificationsSavedAgain:
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class SendsFailedAlert:
    # "discord community" not taking our sends, refused or timed out: told through the others.
    service: NotificationService
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class SendsFailedAlertEnded:
    service: NotificationService
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class CrawlerFunctionLost:
    # A function, such as the crawl, lost after ``rebuilds`` rebuilds in vain: the crawler restarts.
    function: CrawlerFunction
    rebuilds: int
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class WorksStillFailing:
    # An object, such as the aMule client, left unrepaired, ``works`` failing after ``rebuilds``.
    object_name: str
    works: tuple[str, ...]  # as the log names them: "search 'keroro' amuled ed2k"
    rebuilds: int
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class WorksHealthyAgain:
    # An unrepaired object's works all healthy again: its count reset, it is rebuilt again.
    object_name: str
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class WorkBugsAlert:
    # A work meeting a bug at each of its latest ``in_a_row`` turns, such as a search's.
    work_name: str  # as the log names it: "search 'keroro' amuled ed2k"
    in_a_row: int
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class WorkBugsAlertEnded:
    work_name: str
    in_a_row: int
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ProgressStalledAlert:
    # A watched function, such as the crawl on amuled's kad, without progress for that long.
    function: WatchedFunction
    stalled_for_seconds: float
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ProgressStalledAlertEnded:
    function: WatchedFunction
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class SourceFirstUseful:
    # A source read useful for the first time on this node (source points spec, D5).
    source: SourceKey
    source_name: str | None
    file: FileKey
    filename: str  # the clean name, the most sourced
    target_titles: tuple[TargetTitle, ...]  # none for a file without one
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class SourceReappeared:
    # A source useful after ``absent_for_seconds`` with no point, useful or not useful (D9).
    source: SourceKey
    source_name: str | None
    file: FileKey
    filename: str
    target_titles: tuple[TargetTitle, ...]
    absent_for_seconds: float
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class CrawlerStarted:
    download_enabled: bool
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class ReevaluationSummary:
    # One pass: a file is judged or skipped, by a bug, a refused write or a scan that raised.
    files_evaluated: int
    files_skipped: int
    rows_written: int  # by the file judge, a retraction counting as one


@dataclass(kw_only=True, frozen=True)
class ReevaluationReported:
    # The startup reevaluation's pass, run at every start.
    summary: ReevaluationSummary
    node_id: NodeId


type Event = (
    SearchExecuted
    | ClientUnreachable
    | SearchFailed
    | ObservationRecorded
    | DecisionsRecorded
    | DownloadQueued
    | DownloadCompleted
    | DownloadRejected
    | ChannelStatusSampled
    | ChannelNotConnectedAlert
    | ChannelNotConnectedAlertEnded
    | ChannelSearchesFailedAlert
    | ChannelSearchesFailedAlertEnded
    | ClientUnreachableAlert
    | ClientUnreachableAlertEnded
    | ClientPasswordRefusedAlert
    | ClientPasswordRefusedAlertEnded
    | FreeSpaceSampled
    | DiskSpaceLowAlert
    | DiskSpaceLowAlertEnded
    | NotificationsNotSaved
    | NotificationsSavedAgain
    | SendsFailedAlert
    | SendsFailedAlertEnded
    | CrawlerFunctionLost
    | WorksStillFailing
    | WorksHealthyAgain
    | WorkBugsAlert
    | WorkBugsAlertEnded
    | ProgressStalledAlert
    | ProgressStalledAlertEnded
    | SourceFirstUseful
    | SourceReappeared
    | CrawlerStarted
    | ReevaluationReported
)
