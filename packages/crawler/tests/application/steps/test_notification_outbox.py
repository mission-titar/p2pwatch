"""The outbox: one entry per notification and service, the oldest first, each leave waking the
notifier's work, whose wait returns once it holds an entry."""

import asyncio

import pytest

from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.notification_sends import PendingNotification
from p2pwatch.domain.observability.notification_service import Audience, NotificationService
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.wake_subject import WakeSubject
from tests.fakes.adapters.driven.fake_waker import FakeWaker

pytestmark = pytest.mark.asyncio

_ONLINE = RelayedLogLine(message="🟢 node online", severity=Severity.INFO, node_id=NodeId("n1"))
_OFFLINE = RelayedLogLine(message="🔴 node offline", severity=Severity.INFO, node_id=NodeId("n1"))
_DISCORD = NotificationService(scheme="discord", audience=Audience.OPERATIONS)
_NTFY = NotificationService(scheme="ntfy", audience=Audience.OPERATIONS)


def _outbox(*, waker: FakeWaker | None = None) -> NotificationOutbox:
    return NotificationOutbox(waker=waker or FakeWaker())


def _taken(
    outbox: NotificationOutbox, *, service: NotificationService
) -> list[PendingNotification]:
    """Each entry it holds for ``service``, the oldest first, taken out."""
    taken = []
    while (entry := outbox.oldest(service)) is not None:
        taken.append(entry)
        outbox.remove(entry)
    return taken


async def test_each_notification_is_left_for_each_service_each_one_s_taken_oldest_first() -> None:
    outbox = _outbox()
    outbox.leave(_ONLINE, services=[_DISCORD, _NTFY])
    outbox.leave(_OFFLINE, services=[_DISCORD])

    assert (_taken(outbox, service=_DISCORD), _taken(outbox, service=_NTFY)) == (
        [
            PendingNotification(notification=_ONLINE, service=_DISCORD),
            PendingNotification(notification=_OFFLINE, service=_DISCORD),
        ],
        [PendingNotification(notification=_ONLINE, service=_NTFY)],
    )


async def test_a_notification_left_wakes_the_notifier_s_work() -> None:
    waker = FakeWaker()

    _outbox(waker=waker).leave(_ONLINE, services=[_DISCORD])

    assert waker.woken_subjects == [WakeSubject.NOTIFICATION]


async def test_the_wait_returns_once_a_notification_is_left() -> None:
    outbox = _outbox()
    waiting = asyncio.create_task(outbox.wait_for_an_entry(_DISCORD))
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251
    waited_while_empty = not waiting.done()

    outbox.leave(_ONLINE, services=[_DISCORD])
    await asyncio.wait_for(waiting, 1.0)

    assert waited_while_empty


async def test_the_wait_for_one_service_keeps_waiting_while_only_another_s_entries_are_left() -> (
    None
):
    outbox = _outbox()
    waiting = asyncio.create_task(outbox.wait_for_an_entry(_DISCORD))

    outbox.leave(_ONLINE, services=[_NTFY])
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251

    assert not waiting.done()
    waiting.cancel()


async def test_the_wait_returns_at_once_while_it_holds_an_entry() -> None:
    outbox = _outbox()
    outbox.leave(_ONLINE, services=[_DISCORD])
    await outbox.wait_for_an_entry(_DISCORD)  # the wake, taken by this wait

    waiting = asyncio.create_task(outbox.wait_for_an_entry(_DISCORD))
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251

    assert waiting.done()


async def test_a_wake_with_nothing_left_since_the_entries_were_sent_keeps_waiting() -> None:
    outbox = _outbox()
    outbox.leave(_ONLINE, services=[_DISCORD])
    outbox.remove(PendingNotification(notification=_ONLINE, service=_DISCORD))
    waiting = asyncio.create_task(outbox.wait_for_an_entry(_DISCORD))
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251

    assert not waiting.done()
    waiting.cancel()


async def test_a_notification_for_no_service_wakes_nothing_and_holds_no_entry() -> None:
    waker = FakeWaker()
    outbox = _outbox(waker=waker)

    outbox.leave(_ONLINE, services=[])

    assert (outbox.oldest(_DISCORD), waker.woken_subjects) == (None, [])
