"""``AbandonDownloadService``: records an abandon for the next download round."""

from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from p2pwatch.application.services.abandon_download_service import AbandonDownloadService
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.file_key import FileKey, Network

_FILE_ID = FileKey(network=Network.ED2K, native_id="a" * 32).file_id


def test_an_abandon_is_recorded_pending_for_its_file() -> None:
    download_action_store = AsyncioDownloadActionStore()

    AbandonDownloadService(download_action_store).abandon_download(_FILE_ID)

    assert download_action_store.read_pending_actions() == (
        DownloadAction(file_id=_FILE_ID, kind=DownloadActionKind.ABANDON),
    )
