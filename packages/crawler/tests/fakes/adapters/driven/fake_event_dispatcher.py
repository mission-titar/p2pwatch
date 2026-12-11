import asyncio

from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.domain.observability.events import Event


class FakeEventDispatcher(EventDispatcher):
    """Keeps each event a step dispatches, oldest first, and whether the loop had run the callback
    of ``watch_for_a_suspension`` before each."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.suspended_before_each_event: list[bool] = []
        self._suspended = False

    def events_of[E](self, kind: type[E]) -> list[E]:
        """The events of ``kind`` kept, oldest first, such as a cycle's rejections alone."""
        return [event for event in self.events if isinstance(event, kind)]

    def watch_for_a_suspension(self) -> None:
        """Schedules a callback on the loop, which runs only once the running task suspends,
        such as on a write awaited before the dispatch."""
        asyncio.get_running_loop().call_soon(self._suspend)

    def _suspend(self) -> None:
        self._suspended = True

    def dispatch(self, event: Event) -> None:
        self.suspended_before_each_event.append(self._suspended)
        self.events.append(event)
