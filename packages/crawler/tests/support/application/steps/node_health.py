"""The node's health as the tests of the steps that record checks or open alerts build it."""

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.open_alert_writer import OpenAlertWriter
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.observability_dispatcher import EventDispatch
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch


def build_node_health(
    *,
    dispatch: EventDispatch | None = None,
    logger: Logger | None = None,
    open_alert_writer: OpenAlertWriter | None = None,
    wall_clock: WallClock | None = None,
) -> NodeHealth:
    """The node's health over the dispatch, the log, the alerts open and the clock a test reads,
    such as the alerts a status watcher's rules dispatched, over fakes for those it does not."""
    return NodeHealth(
        logger=logger or FakeLogger(),
        dispatch=dispatch or FakeEventDispatch(),
        open_alert_writer=open_alert_writer or InMemoryOpenAlertStore(),
        wall_clock=wall_clock or FakeTime().wall,
    )
