"""``ListNodeMetricsService``: every node metric of the catalog, with the samples the store
holds."""

from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.application.services.list_node_metrics_service import ListNodeMetricsService
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.observability.node_metric import (
    CounterIncrement,
    DecisionLabels,
    NodeCounter,
    NodeGauge,
    NodeMetricSample,
)

_DOWNLOAD_TIER = (("tier", "download"),)


def test_lists_every_node_metric_once_in_the_catalogs_order() -> None:
    node_metric_listing = ListNodeMetricsService(InMemoryNodeMetricStore()).list_node_metrics()
    assert tuple(node_metric_listing.samples_by_node_metric) == (*NodeCounter, *NodeGauge)


def test_an_unlabelled_metric_never_written_has_one_sample_at_zero() -> None:
    node_metric_listing = ListNodeMetricsService(InMemoryNodeMetricStore()).list_node_metrics()
    assert node_metric_listing.samples_by_node_metric[NodeCounter.DOWNLOADS_QUEUED] == (
        NodeMetricSample(node_metric=NodeCounter.DOWNLOADS_QUEUED, labels=(), value=0.0),
    )


def test_a_labelled_metric_lists_the_samples_written_and_none_before() -> None:
    node_metric_store = InMemoryNodeMetricStore()
    node_metric_store.record_increment(
        CounterIncrement(
            counter=NodeCounter.DECISIONS, labels=DecisionLabels(tier=DecisionTier.DOWNLOAD)
        )
    )
    samples_by_node_metric = (
        ListNodeMetricsService(node_metric_store).list_node_metrics().samples_by_node_metric
    )
    assert samples_by_node_metric[NodeCounter.DECISIONS] == (
        NodeMetricSample(node_metric=NodeCounter.DECISIONS, labels=_DOWNLOAD_TIER, value=1.0),
    )
    assert samples_by_node_metric[NodeCounter.SEARCHES] == ()
