from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination

_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY)
_SECOND_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY, ordinal=2)
_NTFY = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)


def test_a_destination_is_named_by_its_scheme_and_its_audience_a_second_alike_by_its_ordinal() -> (
    None
):
    names = [str(destination) for destination in (_DISCORD, _SECOND_DISCORD, _NTFY)]

    assert names == ["discord community", "discord community 2", "ntfy operations"]
