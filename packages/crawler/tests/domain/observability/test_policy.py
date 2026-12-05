"""``plan_observability`` is an exhaustive match: one case per event + each conditional branch
(a rise or not)."""

from datetime import timedelta

import pytest

from p2pwatch.domain.crawler_function import CrawlerFunction
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.file_target_decision import FileTargetDecision, Retraction
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability import events as ev
from p2pwatch.domain.observability.node_metric import (
    ChannelLabels,
    ClientLabels,
    CounterIncrement,
    DecisionLabels,
    GaugeSetting,
    NodeCounter,
    NodeGauge,
    SourceAlertLabels,
)
from p2pwatch.domain.observability.notification import (
    CompletedDownload,
    Notification,
    RelayedLogLine,
    SourceAlert,
    SourceAlertKind,
    TierRise,
)
from p2pwatch.domain.observability.notification_service import Audience, NotificationService
from p2pwatch.domain.observability.policy import (
    ObservabilityPlan,
    audience_of,
    plan_observability,
)
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.source import SourceKey
from p2pwatch.domain.watched_function import WatchedCrawl, WatchedDownloads

_AMULED_KAD = ChannelLabels(client_name=ClientName("amuled"), channel=Channel("kad"))
_AMULED_ED2K = ChannelLabels(client_name=ClientName("amuled"), channel=Channel("ed2k"))
_ED2K_FIRST_USEFUL = SourceAlertLabels(network=Network.ED2K, kind=SourceAlertKind.FIRST_USEFUL)
_ED2K_REAPPEARED = SourceAlertLabels(network=Network.ED2K, kind=SourceAlertKind.REAPPEARED)
_SOURCE = SourceKey(network=Network.ED2K, native_id="1f2e3d4c" * 4)
_FILE = FileKey(network=Network.ED2K, native_id="8f3a1c0b9e7d44a2b6c1f0e9d8a7b6c5")
_062A = (ev.TargetTitle(target_id=TargetId("062A"), title="Les demoiselles cambrioleuses"),)
_NODE_ID = NodeId("titar-node-1")
_DISCORD = NotificationService(scheme="discord", audience=Audience.COMMUNITY)
_AMULED_KAD_CRAWL = WatchedCrawl(client_name=ClientName("amuled"), channel=Channel("kad"))
_AMULED_DOWNLOADS = WatchedDownloads(client_name=ClientName("amuled"))


def _relayed(
    severity: Severity,
    *,
    message: str,
    detail: str | None = None,
    node_metrics: tuple[CounterIncrement | GaugeSetting, ...] = (),
    skipped_service: NotificationService | None = None,
) -> ObservabilityPlan:
    """An operations plan: its log line relayed under the event's node, its two lines joined."""
    return ObservabilityPlan(
        severity=severity,
        message=message if detail is None else f"{message}: {detail}",
        node_metrics=node_metrics,
        notification=RelayedLogLine(
            message=message, detail=detail, severity=severity, node_id=_NODE_ID
        ),
        skipped_service=skipped_service,
    )


CASES: list[tuple[ev.Event, ObservabilityPlan]] = [
    (
        ev.SearchExecuted(
            client_name=ClientName("amuled"),
            channel=Channel("ed2k"),
            observation_count=7,
            skipped_result_count=2,
        ),
        ObservabilityPlan(
            severity=Severity.DEBUG,
            message="search ed2k: 7 observation(s)",
            node_metrics=(
                CounterIncrement(counter=NodeCounter.SEARCHES, labels=_AMULED_ED2K),
                CounterIncrement(
                    counter=NodeCounter.SEARCH_RESULTS_SKIPPED, labels=_AMULED_ED2K, amount=2.0
                ),
            ),
        ),
    ),
    (
        ev.ClientUnreachable(client_name=ClientName("slskd")),
        ObservabilityPlan(
            severity=Severity.WARNING,
            message="slskd unreachable",
            node_metrics=(
                CounterIncrement(
                    counter=NodeCounter.CLIENT_UNREACHABLE,
                    labels=ClientLabels(client_name=ClientName("slskd")),
                ),
            ),
        ),
    ),
    (
        ev.SearchFailed(client_name=ClientName("amuled"), channel=Channel("kad")),
        ObservabilityPlan(
            severity=Severity.WARNING,
            message="search failed on kad",
            node_metrics=(
                CounterIncrement(counter=NodeCounter.SEARCH_FAILURES, labels=_AMULED_KAD),
            ),
        ),
    ),
    (
        ev.ObservationRecorded(client_name=ClientName("amuled"), channel=Channel("kad")),
        ObservabilityPlan(
            severity=Severity.DEBUG,
            message="observation recorded (kad)",
            node_metrics=(CounterIncrement(counter=NodeCounter.OBSERVATIONS, labels=_AMULED_KAD),),
        ),
    ),
    (
        ev.DownloadQueued(target_id=TargetId("062A")),
        ObservabilityPlan(
            severity=Severity.INFO,
            message="download queued: 062A",
            node_metrics=(CounterIncrement(counter=NodeCounter.DOWNLOADS_QUEUED),),
        ),
    ),
    (
        ev.ChannelStatusSampled(
            client_name=ClientName("amuled"),
            channel=Channel("kad"),
            connected=True,
            connectable=False,
        ),
        ObservabilityPlan(
            severity=Severity.DEBUG,
            message="status amuled kad: connected yes, connectable no",
            node_metrics=(
                GaugeSetting(gauge=NodeGauge.CHANNEL_CONNECTED, labels=_AMULED_KAD, value=1.0),
                GaugeSetting(gauge=NodeGauge.CHANNEL_CONNECTABLE, labels=_AMULED_KAD, value=0.0),
            ),
        ),
    ),
    (
        ev.ChannelStatusSampled(
            client_name=ClientName("amuled"),
            channel=Channel("kad"),
            connected=None,
            connectable=None,
        ),
        ObservabilityPlan(
            severity=Severity.DEBUG,
            message="status amuled kad: connected unknown, connectable unknown",
            node_metrics=(
                GaugeSetting(gauge=NodeGauge.CHANNEL_CONNECTED, labels=_AMULED_KAD, value=None),
                GaugeSetting(gauge=NodeGauge.CHANNEL_CONNECTABLE, labels=_AMULED_KAD, value=None),
            ),
        ),
    ),
    (
        ev.ChannelNotConnectedAlert(
            client_name=ClientName("amuled"),
            channel=Channel("ed2k"),
            degraded_for_seconds=300.0,
            node_id=_NODE_ID,
        ),
        _relayed(
            Severity.WARNING,
            message="amuled ed2k: off its network for 5 min",
            detail="impact: no search on ed2k, fewer sources for our downloads",
        ),
    ),
    (
        ev.ChannelNotConnectedAlertEnded(
            client_name=ClientName("amuled"), channel=Channel("ed2k"), node_id=_NODE_ID
        ),
        _relayed(Severity.INFO, message="amuled ed2k: back on its network"),
    ),
    (
        ev.ChannelSearchesFailedAlert(
            client_name=ClientName("amuled"), channel=Channel("ed2k"), node_id=_NODE_ID
        ),
        _relayed(
            Severity.WARNING,
            message="amuled ed2k: the network refuses our searches",
            detail="impact: no search on ed2k",
        ),
    ),
    (
        ev.ChannelSearchesFailedAlertEnded(
            client_name=ClientName("amuled"), channel=Channel("ed2k"), node_id=_NODE_ID
        ),
        _relayed(Severity.INFO, message="amuled ed2k: the network accepts our searches again"),
    ),
    (
        ev.ClientUnreachableAlert(
            client_name=ClientName("amuled"), unreachable_for_seconds=120.0, node_id=_NODE_ID
        ),
        _relayed(
            Severity.WARNING,
            message="amuled unreachable for 2 min",
            detail="impact: no search, no download",
        ),
    ),
    (
        ev.ClientUnreachableAlertEnded(client_name=ClientName("amuled"), node_id=_NODE_ID),
        _relayed(Severity.INFO, message="amuled reachable again"),
    ),
    (
        ev.ClientPasswordRefusedAlert(client_name=ClientName("amuled"), node_id=_NODE_ID),
        _relayed(
            Severity.WARNING,
            message="amuled refuses the password: check the configuration",
            detail="impact: no search, no download",
        ),
    ),
    (
        ev.ClientPasswordRefusedAlertEnded(client_name=ClientName("amuled"), node_id=_NODE_ID),
        _relayed(Severity.INFO, message="amuled accepts the password again"),
    ),
    (
        ev.DownloadRejected(
            client_name=ClientName("amuled"),
            file=_FILE,
            filename="Keroro 062.avi",
            reason="POST /downloads refused the link: invalid link",
            node_id=_NODE_ID,
        ),
        _relayed(
            Severity.WARNING,
            message="download rejected by amuled: `Keroro 062.avi` "
            "(POST /downloads refused the link: invalid link)",
        ),
    ),
    (
        ev.FreeSpaceSampled(free_bytes=5_000),
        ObservabilityPlan(
            severity=Severity.DEBUG,
            message="download disk free: 5000 bytes",
            node_metrics=(
                GaugeSetting(gauge=NodeGauge.DISK_FREE_BYTES, labels=None, value=5_000.0),
            ),
        ),
    ),
    (
        ev.DiskSpaceLowAlert(
            client_name=ClientName("amuled"), min_free_bytes=10 * 2**30, node_id=_NODE_ID
        ),
        _relayed(
            Severity.WARNING,
            message="amuled download disk low: under the 10.0 GiB floor",
            detail="impact: no new download",
        ),
    ),
    (
        ev.DiskSpaceLowAlertEnded(client_name=ClientName("amuled"), node_id=_NODE_ID),
        _relayed(Severity.INFO, message="amuled download disk above its floor again"),
    ),
    (
        ev.NotificationsNotSaved(node_id=_NODE_ID),
        _relayed(
            Severity.WARNING,
            message="notifications not saved in local.db",
            detail="impact: lost at the next restart",
        ),
    ),
    (
        ev.NotificationsSavedAgain(node_id=_NODE_ID),
        _relayed(Severity.INFO, message="notifications saved again"),
    ),
    (
        ev.SendsFailedAlert(service=_DISCORD, node_id=_NODE_ID),
        _relayed(
            Severity.WARNING,
            message="discord community does not take our notifications",
            detail="impact: the notifications sent to it are lost",
            skipped_service=_DISCORD,
        ),
    ),
    (
        ev.SendsFailedAlertEnded(service=_DISCORD, node_id=_NODE_ID),
        _relayed(
            Severity.INFO,
            message="discord community takes our notifications again",
            skipped_service=_DISCORD,
        ),
    ),
    *[
        (
            ev.WorksStillFailing(
                object_name="client amuled", works=works, rebuilds=3, node_id=_NODE_ID
            ),
            _relayed(
                Severity.WARNING,
                message=f"client amuled: {failing} still failing after 3 rebuilds",
                detail=f"cause: a bug of {own} own, "
                "or a shared state a crawler restart would renew",
            ),
        )
        for works, failing, own in [
            (("search 'keroro' amuled ed2k",), "search 'keroro' amuled ed2k", "its"),
            (
                ("search 'keroro' amuled ed2k", "search 'titar' amuled ed2k"),
                "search 'keroro' amuled ed2k, search 'titar' amuled ed2k",
                "their",
            ),
        ]
    ],
    (
        ev.WorksHealthyAgain(object_name="client amuled", node_id=_NODE_ID),
        _relayed(Severity.INFO, message="client amuled: every work healthy again"),
    ),
    (
        ev.WorkBugsAlert(work_name="search 'keroro' amuled ed2k", in_a_row=3, node_id=_NODE_ID),
        _relayed(
            Severity.WARNING,
            message="search 'keroro' amuled ed2k: a bug at each of its last 3 turns",
            detail="cause: a bug in p2pwatch, its trace in the log",
        ),
    ),
    (
        ev.WorkBugsAlertEnded(
            work_name="search 'keroro' amuled ed2k", in_a_row=3, node_id=_NODE_ID
        ),
        _relayed(
            Severity.INFO, message="search 'keroro' amuled ed2k: 3 turns in a row without a bug"
        ),
    ),
    (
        ev.ProgressStalledAlert(
            function=_AMULED_KAD_CRAWL, stalled_for_seconds=900.0, node_id=_NODE_ID
        ),
        _relayed(
            Severity.WARNING,
            message="search stalled on amuled kad for 15 min",
            detail="cause: see the other alerts or the log",
        ),
    ),
    (
        ev.ProgressStalledAlertEnded(function=_AMULED_KAD_CRAWL, node_id=_NODE_ID),
        _relayed(Severity.INFO, message="search on amuled kad moving again"),
    ),
    (
        ev.ProgressStalledAlert(
            function=_AMULED_DOWNLOADS, stalled_for_seconds=900.0, node_id=_NODE_ID
        ),
        _relayed(
            Severity.WARNING,
            message="downloads stalled on amuled for 15 min",
            detail="cause: see the other alerts or the log",
        ),
    ),
    (
        ev.ProgressStalledAlertEnded(function=_AMULED_DOWNLOADS, node_id=_NODE_ID),
        _relayed(Severity.INFO, message="downloads on amuled moving again"),
    ),
    *[
        (
            ev.CrawlerFunctionLost(function=function, rebuilds=3, node_id=_NODE_ID),
            _relayed(
                Severity.WARNING,
                message=f"{lost}: {works} failing after 3 rebuilds",
                detail="impact: the crawler restarts",
            ),
        )
        for function, lost, works in [
            (CrawlerFunction.WEBUI, "the webui lost", "its thread watch"),
            (CrawlerFunction.NOTIFICATIONS, "the notifications lost", "every notification sending"),
            (CrawlerFunction.CRAWL, "the crawl lost", "every search"),
            (CrawlerFunction.DOWNLOADS, "the downloads lost", "every download and source tracking"),
        ]
    ],
    (
        ev.CrawlerStarted(download_enabled=True, node_id=_NODE_ID),
        _relayed(Severity.INFO, message="🟢 node online (download on)"),
    ),
    (
        ev.CrawlerStarted(download_enabled=False, node_id=_NODE_ID),
        _relayed(Severity.INFO, message="🟢 node online (download off)"),
    ),
    (
        ev.ReevaluationReported(
            summary=ev.ReevaluationSummary(files_evaluated=2162, files_skipped=0, rows_written=29),
            node_id=_NODE_ID,
        ),
        _relayed(Severity.INFO, message="Reevaluation: 2162 files judged, 29 decisions changed"),
    ),
    (
        ev.ReevaluationReported(
            summary=ev.ReevaluationSummary(files_evaluated=2159, files_skipped=3, rows_written=29),
            node_id=_NODE_ID,
        ),
        _relayed(
            Severity.WARNING,
            message="Reevaluation: 2159 of 2162 files judged, 29 decisions changed, 3 skipped "
            "(their decisions may be stale)",
        ),
    ),
    (
        ev.SourceFirstUseful(
            source=_SOURCE,
            source_name="AnimuseeFMR",
            file=_FILE,
            filename="Keroro 062.avi",
            target_titles=_062A,
            node_id=_NODE_ID,
        ),
        ObservabilityPlan(
            severity=Severity.INFO,
            message="source 1f2e3d4c… useful for the first time: Keroro 062.avi",
            node_metrics=(
                CounterIncrement(counter=NodeCounter.SOURCE_ALERTS, labels=_ED2K_FIRST_USEFUL),
            ),
            notification=SourceAlert(
                kind=SourceAlertKind.FIRST_USEFUL,
                source=_SOURCE,
                source_name="AnimuseeFMR",
                absent_for=None,
                target_titles=_062A,
                filename="Keroro 062.avi",
                node_id=_NODE_ID,
            ),
        ),
    ),
    (
        ev.SourceReappeared(
            source=_SOURCE,
            source_name="AnimuseeFMR",
            file=_FILE,
            filename="Keroro 062.avi",
            target_titles=_062A,
            absent_for_seconds=93_600.0,
            node_id=_NODE_ID,
        ),
        ObservabilityPlan(
            severity=Severity.INFO,
            message="source 1f2e3d4c… reappeared after 26 h: Keroro 062.avi",
            node_metrics=(
                CounterIncrement(counter=NodeCounter.SOURCE_ALERTS, labels=_ED2K_REAPPEARED),
            ),
            notification=SourceAlert(
                kind=SourceAlertKind.REAPPEARED,
                source=_SOURCE,
                source_name="AnimuseeFMR",
                absent_for=timedelta(hours=26),
                target_titles=_062A,
                filename="Keroro 062.avi",
                node_id=_NODE_ID,
            ),
        ),
    ),
]


# Also the catalog's guardrail: a policy writing an instruction that misfits its node metric raises.
def test_plan_observability_maps_every_event() -> None:
    for event, expected in CASES:
        assert plan_observability(event) == expected, f"wrong ObservabilityPlan for {event!r}"


_HASH = "8f3a1c0b9e7d44a2b6c1f0e9d8a7b6c5"


def _decisions(*changes: ev.DecisionChange) -> ev.DecisionsRecorded:
    return ev.DecisionsRecorded(
        file=FileKey(network=Network.ED2K, native_id=_HASH),
        filename="Keroro 062.avi",
        size_bytes=367_185_920,
        changes=changes,
        node_id=_NODE_ID,
    )


def _decision(target_id: TargetId, *, label: str) -> FileTargetDecision:
    """The decision a log line names ``label``: a tier, or ``retracted``."""
    if label == "retracted":
        return Retraction(target_id=target_id)
    return DecisionRecord(target_id=target_id, rule_name="rule", tier=DecisionTier(label))


def _change(target_id: TargetId, *, before: str | None, after: str) -> ev.DecisionChange:
    title = {"062A": "Les demoiselles cambrioleuses", "062B": "Le grand combat sous-marin"}
    previous = None if before is None else _decision(target_id, label=before)
    return ev.DecisionChange(
        target_id=target_id,
        title=title[target_id],
        previous_decision=previous,
        new_decision=_decision(target_id, label=after),
    )


@pytest.mark.parametrize(
    ("before", "after", "notified"),
    [
        (None, "notify", True),
        (None, "download", True),
        ("retracted", "notify", True),
        ("retracted", "download", True),
        ("notify", "download", True),
        ("catalog", "notify", True),
        ("download", "download", False),
        ("notify", "notify", False),
        ("download", "notify", False),
        ("notify", "catalog", False),
        (None, "catalog", False),
        ("download", "retracted", False),
    ],
)
def test_only_a_rise_to_notify_or_download_reaches_the_community(
    *, before: str | None, after: str, notified: bool
) -> None:
    plan = plan_observability(_decisions(_change(TargetId("062A"), before=before, after=after)))
    assert (plan.notification is not None) == notified
    assert plan.node_metrics == (
        CounterIncrement(
            counter=NodeCounter.DECISIONS,
            labels=DecisionLabels(
                tier="retracted" if after == "retracted" else DecisionTier(after)
            ),
        ),
    )


_062A_062B = (
    ev.TargetTitle(target_id=TargetId("062A"), title="Les demoiselles cambrioleuses"),
    ev.TargetTitle(target_id=TargetId("062B"), title="Le grand combat sous-marin"),
)


def test_a_file_with_risen_targets_is_one_rise_naming_the_file_and_targets() -> None:
    plan = plan_observability(
        _decisions(
            _change(TargetId("062A"), before=None, after="download"),
            _change(TargetId("062B"), before=None, after="notify"),
        )
    )
    assert plan.notification == TierRise(
        tier=DecisionTier.DOWNLOAD,
        target_titles=_062A_062B,
        file=FileKey(network=Network.ED2K, native_id=_HASH),
        filename="Keroro 062.avi",
        size_bytes=367_185_920,
        node_id=_NODE_ID,
    )
    assert plan.node_metrics == (
        CounterIncrement(
            counter=NodeCounter.DECISIONS, labels=DecisionLabels(tier=DecisionTier.DOWNLOAD)
        ),
        CounterIncrement(
            counter=NodeCounter.DECISIONS, labels=DecisionLabels(tier=DecisionTier.NOTIFY)
        ),
    )


def test_the_rise_lists_only_the_risen_targets_under_their_highest_tier() -> None:
    plan = plan_observability(
        _decisions(
            _change(TargetId("062A"), before="catalog", after="notify"),
            _change(TargetId("062B"), before="notify", after="retracted"),
        )
    )
    assert isinstance(plan.notification, TierRise)
    assert (plan.notification.tier, plan.notification.target_titles) == (
        DecisionTier.NOTIFY,
        (ev.TargetTitle(target_id=TargetId("062A"), title="Les demoiselles cambrioleuses"),),
    )


def test_decisions_log_one_line_listing_every_change() -> None:
    plan = plan_observability(
        _decisions(
            _change(TargetId("062A"), before=None, after="download"),
            _change(TargetId("062B"), before="notify", after="retracted"),
        )
    )
    assert plan.severity == Severity.INFO
    assert plan.message == (
        f"decisions for Keroro 062.avi ({_HASH}): 062A none → download, 062B notify → retracted"
    )


def test_a_change_without_a_rise_has_no_notification() -> None:
    plan = plan_observability(
        _decisions(_change(TargetId("062A"), before="download", after="notify"))
    )
    assert plan.notification is None


def test_a_completed_download_notifies_its_targets_and_file() -> None:
    plan = plan_observability(
        ev.DownloadCompleted(
            file=FileKey(network=Network.ED2K, native_id=_HASH),
            filename="Keroro `062`.avi",
            target_titles=_062A_062B,
            node_id=_NODE_ID,
        )
    )
    assert plan == ObservabilityPlan(
        severity=Severity.SUCCESS,
        message="✅ download completed: 062A, 062B",
        node_metrics=(CounterIncrement(counter=NodeCounter.DOWNLOADS_COMPLETED),),
        notification=CompletedDownload(
            target_titles=_062A_062B, filename="Keroro `062`.avi", node_id=_NODE_ID
        ),
    )


def test_a_rejected_download_relays_its_filename_as_code_none_of_its_backticks_closing_it() -> None:
    plan = plan_observability(
        ev.DownloadRejected(
            client_name=ClientName("amuled"),
            file=_FILE,
            filename="[Keroro `062`](https://example.org) *_||.avi",
            reason="invalid link",
            node_id=_NODE_ID,
        )
    )
    assert plan.notification == RelayedLogLine(
        message="download rejected by amuled: `[Keroro '062'](https://example.org) *_||.avi` "
        "(invalid link)",
        severity=Severity.WARNING,
        node_id=_NODE_ID,
    )


def test_a_completed_download_without_a_target_logs_unknown() -> None:
    plan = plan_observability(
        ev.DownloadCompleted(
            file=FileKey(network=Network.ED2K, native_id=_HASH),
            filename="Keroro 062.avi",
            target_titles=(),
            node_id=_NODE_ID,
        )
    )
    assert plan.message == "✅ download completed: unknown"


@pytest.mark.parametrize(
    ("notification", "audience"),
    [
        (
            TierRise(
                tier=DecisionTier.NOTIFY,
                target_titles=_062A,
                file=_FILE,
                filename="Keroro 062.avi",
                size_bytes=1,
                node_id=_NODE_ID,
            ),
            "community",
        ),
        (
            SourceAlert(
                kind=SourceAlertKind.FIRST_USEFUL,
                source=_SOURCE,
                source_name=None,
                absent_for=None,
                target_titles=(),
                filename="k.avi",
                node_id=_NODE_ID,
            ),
            "community",
        ),
        (
            CompletedDownload(target_titles=_062A, filename="Keroro 062.avi", node_id=_NODE_ID),
            "community",
        ),
        (RelayedLogLine(message="x", severity=Severity.WARNING, node_id=_NODE_ID), "operations"),
    ],
)
def test_a_notification_goes_to_the_audience_its_kind_names(
    *, notification: Notification, audience: str
) -> None:
    assert audience_of(notification) is Audience(audience)


def test_a_source_without_a_name_or_a_target_is_alerted_without_them() -> None:
    plan = plan_observability(
        ev.SourceFirstUseful(
            source=_SOURCE,
            source_name=None,
            file=_FILE,
            filename="Keroro 062.avi",
            target_titles=(),
            node_id=_NODE_ID,
        )
    )
    assert plan.notification == SourceAlert(
        kind=SourceAlertKind.FIRST_USEFUL,
        source=_SOURCE,
        source_name=None,
        absent_for=None,
        target_titles=(),
        filename="Keroro 062.avi",
        node_id=_NODE_ID,
    )
