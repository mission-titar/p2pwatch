from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from tests.contracts.application.ports.driven.notifier_contract import NotifierContract
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE, FakeNotifier


class TestFakeNotifier(NotifierContract):
    def notifier(self) -> Notifier:
        self._built = FakeNotifier()
        return self._built

    def refusing_notifier(self) -> Notifier:
        return FakeNotifier(refusing=ONE_DESTINATION_PER_AUDIENCE)

    def configured_destinations(self) -> tuple[NotificationDestination, ...]:
        return ONE_DESTINATION_PER_AUDIENCE

    def sent_under(self) -> list[str]:
        return [str(node_id) for node_id in self._built.node_ids]
