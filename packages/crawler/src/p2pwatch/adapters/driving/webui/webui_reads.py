"""``WebuiReads``: what the webui's pages read the two databases through."""

from dataclasses import dataclass

from p2pwatch.application.ports.driving.crawl_summarizer import CrawlSummarizer
from p2pwatch.application.ports.driving.file_describer import FileDescriber
from p2pwatch.application.ports.driving.file_lister import FileLister
from p2pwatch.application.ports.driving.node_describer import NodeDescriber
from p2pwatch.application.ports.driving.source_describer import SourceDescriber
from p2pwatch.application.ports.driving.source_lister import SourceLister
from p2pwatch.application.ports.driving.source_name_describer import SourceNameDescriber


@dataclass(kw_only=True, frozen=True)
class WebuiReads:
    """The seven use cases reading a database, such as the files list behind ``/files``, built on
    the connections of the thread that serves the pages."""

    crawl_summarizer: CrawlSummarizer
    node_describer: NodeDescriber
    file_lister: FileLister
    file_describer: FileDescriber
    source_lister: SourceLister
    source_describer: SourceDescriber
    source_name_describer: SourceNameDescriber
