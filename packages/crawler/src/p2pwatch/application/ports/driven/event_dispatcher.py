"""``EventDispatcher``: hands a step's event to the operator, as a log line, node metrics and a
notification."""

from abc import ABC, abstractmethod

from p2pwatch.domain.observability.events import Event


class EventDispatcher(ABC):
    """Dispatches each event a step emits, such as a decision recorded on a file."""

    @abstractmethod
    def dispatch(self, event: Event) -> None:
        """The event's log line, node metrics and notification are left before it returns."""
