"""What a ``Notifier`` sends an audience, each notification carrying the node that sent it.

Plain values: the notifier writes them out, Markdown included."""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.observability.events import TargetTitle
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.source import SourceKey


@dataclass(kw_only=True, frozen=True)
class TierRise:
    """A file's targets risen to ``tier``, the highest of them."""

    tier: DecisionTier
    target_titles: tuple[TargetTitle, ...]
    file: FileKey
    filename: str
    size_bytes: int
    node_id: NodeId


class SourceAlertKind(StrEnum):
    """Why a source is news, the value its metric label."""

    FIRST_USEFUL = "first_useful"
    REAPPEARED = "reappeared"


@dataclass(kw_only=True, frozen=True)
class SourceAlert:
    """A source useful on a file, ``absent_for`` that long before, ``None`` for a first one."""

    kind: SourceAlertKind
    source: SourceKey
    source_name: str | None
    absent_for: timedelta | None
    target_titles: tuple[TargetTitle, ...]
    filename: str
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class CompletedDownload:
    """A file the client finished downloading, with every download target it holds."""

    target_titles: tuple[TargetTitle, ...]
    filename: str
    node_id: NodeId


@dataclass(kw_only=True, frozen=True)
class RelayedLogLine:
    """An event's log line, relayed unchanged: ``message``, then an alert's or "node online"'s
    second line, ``detail``, such as "alerts reset", which the log joins to it with ``: ``."""

    message: str
    detail: str | None = None
    severity: Severity
    node_id: NodeId


type Notification = TierRise | SourceAlert | CompletedDownload | RelayedLogLine
