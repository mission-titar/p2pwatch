"""Who a notification is for, and the destinations the notifier sends to, each for one audience."""

from dataclasses import dataclass
from enum import Enum


class Audience(Enum):
    """Consumer of a notification (E-D7): the VALUE is the apprise tag."""

    COMMUNITY = "community"
    OPERATIONS = "operations"


@dataclass(kw_only=True, frozen=True)
class NotificationDestination:
    """One destination the notifier sends to, such as a Discord webhook for the community: named by
    its URL's scheme and its audience, never by its URL, which carries the webhook's token."""

    scheme: str
    audience: Audience
    ordinal: int = 1  # a second Discord webhook for the community is "discord community 2"

    def __str__(self) -> str:
        named = f"{self.scheme} {self.audience.value}"
        return named if self.ordinal == 1 else f"{named} {self.ordinal}"
