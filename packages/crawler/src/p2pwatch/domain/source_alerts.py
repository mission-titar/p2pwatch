"""Whether a source's useful reading is news to the community
(2026-10-13-append-only-source-points.md, D5). Pure."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from p2pwatch.domain.source import EarlierSourceObservations, SourceRole, SourceUsefulness


@dataclass(kw_only=True, frozen=True)
class FirstUseful:
    """The source never had a useful observation on this node."""


@dataclass(kw_only=True, frozen=True)
class Reappeared:
    """The source had no useful or not-useful observation on this node for ``absent_for``."""

    absent_for: timedelta


def source_alert(
    role: SourceRole,
    *,
    earlier_source_observations: EarlierSourceObservations,
    round_started_at: datetime,
    reappeared_after: timedelta,
) -> FirstUseful | Reappeared | None:
    """The alert a reading with ``role`` raises, from the source's observations before the round."""
    if role.usefulness is not SourceUsefulness.USEFUL:
        return None
    if not earlier_source_observations.has_useful_source_observation:
        return FirstUseful()
    latest = earlier_source_observations.latest_known_at
    if latest is None or round_started_at - latest <= reappeared_after:
        return None
    return Reappeared(absent_for=round_started_at - latest)
