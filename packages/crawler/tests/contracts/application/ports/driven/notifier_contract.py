"""The promise of the ``Notifier`` port."""

from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import NotificationRefusedError
from p2pwatch.domain.observability.severity import Severity

_LINE = RelayedLogLine(message="online", severity=Severity.INFO, node_id=NodeId("titar-node-1"))
_OTHER_NODE_S_LINE = RelayedLogLine(
    message="online", severity=Severity.INFO, node_id=NodeId("titar-node-2")
)


class NotifierContract(ABC):
    @abstractmethod
    def notifier(self) -> Notifier:
        """A notifier built anew at each call on one configuration of two destinations or more, each
        taking every send."""

    @abstractmethod
    def refusing_notifier(self) -> Notifier:
        """A notifier on the same configuration, each of its destinations refusing every send."""

    @abstractmethod
    def configured_destinations(self) -> tuple[NotificationDestination, ...]:
        """The destinations of that configuration, in the order configured."""

    @abstractmethod
    def sent_under(self) -> list[str]:
        """The name each send of the notifier built latest went under, in order, as its destination
        shows it."""

    def test_two_notifiers_built_on_one_configuration_list_the_same_destinations(self) -> None:
        destinations = self.notifier().destinations()

        assert len(destinations) >= 2
        assert self.notifier().destinations() == destinations

    def test_its_destinations_come_in_the_order_configured(self) -> None:
        assert self.notifier().destinations() == self.configured_destinations()

    @pytest.mark.asyncio
    async def test_a_send_its_destination_takes_raises_nothing(self) -> None:
        notifier = self.notifier()

        for destination in notifier.destinations():
            await notifier.notify(destination, notification=_LINE)

    @pytest.mark.asyncio
    async def test_each_notification_is_sent_under_the_name_of_the_node_it_carries(self) -> None:
        notifier = self.notifier()
        destination = notifier.destinations()[0]

        await notifier.notify(destination, notification=_LINE)
        await notifier.notify(destination, notification=_OTHER_NODE_S_LINE)

        first, second = self.sent_under()
        assert ("titar-node-1" in first, "titar-node-2" in second) == (True, True)

    @pytest.mark.asyncio
    async def test_a_send_its_destination_refuses_raises_notification_refused(self) -> None:
        notifier = self.refusing_notifier()

        for destination in notifier.destinations():
            with pytest.raises(NotificationRefusedError):
                await notifier.notify(destination, notification=_LINE)
