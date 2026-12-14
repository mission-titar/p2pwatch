"""``ResumeDownloadService``: records a resume for the next download round."""

from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from p2pwatch.application.services.resume_download_service import ResumeDownloadService
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.file_key import FileKey, Network

_FILE_ID = FileKey(network=Network.ED2K, native_id="a" * 32).file_id


def test_a_resume_is_recorded_pending_for_its_file() -> None:
    download_action_store = AsyncioDownloadActionStore()

    ResumeDownloadService(download_action_store).resume_download(_FILE_ID)

    assert download_action_store.read_pending_actions() == (
        DownloadAction(file_id=_FILE_ID, kind=DownloadActionKind.RESUME),
    )
