"""``WatchedFunction``: a function as its progress is watched, which stalls after 15 minutes
without progress by default: the crawl on one channel of a client, or the downloads on a client."""

from dataclasses import dataclass

from p2pwatch.domain.identifiers import Channel, ClientName


@dataclass(kw_only=True, frozen=True)
class WatchedCrawl:
    """The crawl on one channel of a client, such as amuled's kad, which a search progresses."""

    client_name: ClientName
    channel: Channel


@dataclass(kw_only=True, frozen=True)
class WatchedDownloads:
    """The downloads on a client, such as amuled's, which a download round progresses."""

    client_name: ClientName


# Never a part, which is an external dependency.
type WatchedFunction = WatchedCrawl | WatchedDownloads
