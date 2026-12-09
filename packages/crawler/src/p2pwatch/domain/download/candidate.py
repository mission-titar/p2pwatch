"""A file the download job may queue."""

from dataclasses import dataclass

from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.matching.identifiers import TargetId


@dataclass(kw_only=True, frozen=True)
class DownloadCandidate:
    """A file whose latest decision for ``target_id`` is tier=download, for the download job."""

    file: FileKey
    target_id: TargetId
