from dataclasses import dataclass

from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.domain.observability.events import Event


@dataclass(frozen=True, kw_only=True)
class FakeRefusingEventDispatcher(EventDispatcher):
    """Raises ``refused`` at each event of ``refused_kind``, every event by default, such as an
    alert's end the outbox cannot hold."""

    refused: Exception
    refused_kind: type[object] = object

    def dispatch(self, event: Event) -> None:
        if isinstance(event, self.refused_kind):
            raise self.refused
