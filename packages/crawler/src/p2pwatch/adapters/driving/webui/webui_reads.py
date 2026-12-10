"""``WebuiReads``: what the webui's pages read the two databases through."""

from dataclasses import dataclass

from p2pwatch.application.ports.driving.describe_file_use_case import DescribeFileUseCase
from p2pwatch.application.ports.driving.describe_node_use_case import DescribeNodeUseCase
from p2pwatch.application.ports.driving.describe_source_name_use_case import (
    DescribeSourceNameUseCase,
)
from p2pwatch.application.ports.driving.describe_source_use_case import DescribeSourceUseCase
from p2pwatch.application.ports.driving.list_files_use_case import ListFilesUseCase
from p2pwatch.application.ports.driving.list_sources_use_case import ListSourcesUseCase
from p2pwatch.application.ports.driving.summarize_crawl_use_case import SummarizeCrawlUseCase


@dataclass(kw_only=True, frozen=True)
class WebuiReads:
    """The seven use cases reading a database, such as the files list behind ``/files``, built on
    the connections of the thread that serves the pages."""

    summarize_crawl_use_case: SummarizeCrawlUseCase
    describe_node_use_case: DescribeNodeUseCase
    list_files_use_case: ListFilesUseCase
    describe_file_use_case: DescribeFileUseCase
    list_sources_use_case: ListSourcesUseCase
    describe_source_use_case: DescribeSourceUseCase
    describe_source_name_use_case: DescribeSourceNameUseCase
