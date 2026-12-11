"""Apprise notifier: each URL a destination, named by its scheme and its audience.

ADAPTER circle (implements ``Notifier``). A destination is named by its URL's scheme and audience,
never by its URL, which carries a webhook's token. On a ``node_id``'s first notification to a
destination, one apprise object is built holding its URL alone, so each send has its own
answer. A ``node_prefix`` destination's title is PREFIXED with the ``node_id`` (distributed
network). A community kind's title, Markdown body and notify type are written here; a relayed log
line is sent untitled, its second line under its first, its severity mapped. Every message is
markdown (a Discord embed) with every ``@`` neutralised, and each apprise object's asset names the
node (spec discord-embed-notifications §4). Any answer but a success raises
``NotificationRefusedError``, a URL apprise could not load included. ``apprise_factory`` builds
an apprise object: ``apprise.Apprise`` from the composition. The timeout lives in the notifier's
job, which absorbs a failed send.

DECISION (audit 2026-06-23 / security-network#2): the apprise egress (Slack, Discord, SMTP,
etc. webhooks) traverses the crawler's HOST network, not the VPN. The packaging spec accepts this
tradeoff: the P2P kill-switch stays effective (eD2k blocked outside the VPN, anonymity preserved);
only the notification IP↔webhook CORRELATION remains (an operator who notifies on Slack exposes
their host's IP to Slack, not their P2P traffic). This is a DELIBERATE choice, not a flaw."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Protocol, assert_never

import apprise

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.ed2k_link import build_ed2k_link
from p2pwatch.domain.file_key import Network
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.observability.events import TargetTitle
from p2pwatch.domain.observability.notification import (
    CompletedDownload,
    Notification,
    RelayedLogLine,
    SourceAlert,
    SourceAlertKind,
    TierRise,
)
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import NotificationRefusedError
from p2pwatch.domain.observability.policy import code_span
from p2pwatch.domain.observability.severity import Severity

# (url, audience, node_prefix), from the config's ``observability.notifications``.
AppriseDestinationConfigs = Sequence[tuple[str, Audience, bool]]

_NOTIFY_TYPES: dict[Severity, object] = {
    Severity.DEBUG: apprise.NotifyType.INFO,
    Severity.INFO: apprise.NotifyType.INFO,
    Severity.SUCCESS: apprise.NotifyType.SUCCESS,
    Severity.WARNING: apprise.NotifyType.WARNING,
}


_RISE_TITLES = {DecisionTier.DOWNLOAD: "📥 Download", DecisionTier.NOTIFY: "🔎 Notify"}
_SOURCE_ALERT_TITLES = {
    SourceAlertKind.FIRST_USEFUL: "📥 Source useful for the first time",
    SourceAlertKind.REAPPEARED: "🔁 Source reappeared",
}


def _targets_section(target_titles: tuple[TargetTitle, ...]) -> str:
    return "**Targets**\n" + (
        "\n".join(f"{t.target_id} - {t.title}" for t in target_titles) or "unknown"
    )


def _rise_body(rise: TierRise) -> str:
    match rise.file.network:
        case Network.ED2K:
            link = build_ed2k_link(
                rise.filename, size_bytes=rise.size_bytes, native_id=rise.file.native_id
            )
        case _:  # pragma: no cover
            assert_never(rise.file.network)
    return (
        _targets_section(rise.target_titles)
        + f"\n\n**File**\n{rise.size_bytes / 2**20:.1f} MiB - {code_span(rise.filename)}"
        + f"\n\n**ed2k**\n`{link}`"
    )


def _source_state(absent_for: timedelta | None) -> str:
    """The phrase the source alert's log line also says."""
    if absent_for is None:
        return "useful for the first time"
    return f"reappeared after {absent_for / timedelta(hours=1):.0f} h"


def _source_alert_body(alert: SourceAlert) -> str:
    short = f"{alert.source.native_id[:8]}…"  # as the webui shortens a hash
    named = f"{code_span(alert.source_name)} " if alert.source_name else ""
    sections = [f"**Source**\n{named}{short}, {_source_state(alert.absent_for)}"]
    if alert.target_titles:
        sections.append(_targets_section(alert.target_titles))
    sections.append(f"**File**\n{code_span(alert.filename)}")
    return "\n\n".join(sections)


def _completed_download_body(completed: CompletedDownload) -> str:
    return _targets_section(completed.target_titles) + (
        f"\n\n**File**\n{code_span(completed.filename)}"
    )


def _message(notification: Notification) -> tuple[str, str, object]:
    """The notification's title, Markdown body and apprise notify type."""
    match notification:
        case TierRise():
            title, body = _RISE_TITLES[notification.tier], _rise_body(notification)
            return title, body, apprise.NotifyType.INFO
        case SourceAlert():
            title = _SOURCE_ALERT_TITLES[notification.kind]
            return title, _source_alert_body(notification), apprise.NotifyType.INFO
        case CompletedDownload():
            body = _completed_download_body(notification)
            return "✅ Downloaded", body, apprise.NotifyType.SUCCESS
        case RelayedLogLine():  # untitled: the log line is the whole message
            lines = (notification.message, notification.detail)
            body = "\n".join(line for line in lines if line is not None)
            return "", body, _NOTIFY_TYPES[notification.severity]
        case _:  # pragma: no cover
            assert_never(notification)


# apprise extracts "@word", "<@id>" and "<@&id>" from markdown into pings: a zero-width space breaks
# every one of them, and p2pwatch never mentions anyone.
_NO_MENTION = "@\u200b"


class AppriseFactory(Protocol):
    def __call__(self, *, asset: apprise.AppriseAsset) -> apprise.Apprise: ...


def _scheme(url: str) -> str:
    """The URL's scheme, such as ``discord``; ``unknown`` without one, the rest may be a token."""
    scheme, separator, _ = url.partition("://")
    return scheme.lower() if separator else "unknown"


class AppriseNotifier(Notifier):
    """``Notifier`` adapter: each URL a destination, sent to through an apprise object holding
    that URL alone, one per node."""

    def __init__(
        self, destination_configs: AppriseDestinationConfigs, *, apprise_factory: AppriseFactory
    ) -> None:
        self._url_and_prefix_of: dict[NotificationDestination, tuple[str, bool]] = {}
        for url, audience, node_prefix in destination_configs:
            scheme = _scheme(url)
            alike = sum(
                (s.scheme, s.audience) == (scheme, audience) for s in self._url_and_prefix_of
            )
            destination = NotificationDestination(
                scheme=scheme, audience=audience, ordinal=alike + 1
            )
            self._url_and_prefix_of[destination] = (url, node_prefix)
        self._apprise_factory = apprise_factory
        self._apprise_of: dict[tuple[NodeId, NotificationDestination], apprise.Apprise] = {}

    def destinations(self) -> tuple[NotificationDestination, ...]:
        return tuple(self._url_and_prefix_of)

    def _apprise(self, destination: NotificationDestination, *, node_id: NodeId) -> apprise.Apprise:
        """The apprise object sending ``node_id``'s notifications to ``destination``, built at the
        first one."""
        # Per node: apprise hands the asset, the name the message is sent under, to a URL it adds.
        if (node_id, destination) in self._apprise_of:
            return self._apprise_of[node_id, destination]
        # No image: a Discord webhook keeps its own avatar.
        asset = apprise.AppriseAsset(
            app_id=f"p2pwatch - {node_id}",
            app_url="https://github.com/mission-titar/p2pwatch",
            image_url_mask="",
            image_url_logo="",
        )
        apprise_object = self._apprise_factory(asset=asset)
        # A URL apprise cannot load is left out: each send then answers that nothing matched.
        apprise_object.add(self._url_and_prefix_of[destination][0])
        self._apprise_of[node_id, destination] = apprise_object
        return apprise_object

    async def notify(
        self, destination: NotificationDestination, *, notification: Notification
    ) -> None:
        title, body, notify_type = _message(notification)
        node_id = notification.node_id
        _, node_prefix = self._url_and_prefix_of[destination]
        heading = f"[{node_id}] {title}".rstrip() if node_prefix else title
        result = await self._apprise(destination, node_id=node_id).async_notify(
            title=heading.replace("@", _NO_MENTION),
            body=body.replace("@", _NO_MENTION),
            body_format=apprise.NotifyFormat.MARKDOWN,
            notify_type=notify_type,
        )
        if result.status is apprise.AppriseResultStatus.NOMATCH:
            raise NotificationRefusedError("apprise could not load its URL")
        if result.status is not apprise.AppriseResultStatus.SUCCESS:
            raise NotificationRefusedError(f"the service refused it ({result.status.name})")
