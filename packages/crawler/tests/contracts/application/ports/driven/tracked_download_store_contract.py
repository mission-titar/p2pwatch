"""The promise of the ``TrackedDownloadReader`` and ``TrackedDownloadWriter`` pair."""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from random import Random

import pytest

from p2pwatch.application.ports.driven.tracked_download_reader import TrackedDownloadReader
from p2pwatch.application.ports.driven.tracked_download_writer import TrackedDownloadWriter
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload
from p2pwatch.domain.store_error import StoreError
from tests.support.domain.download.status import draw_download_status
from tests.support.domain.file_target_decision import draw_target_id
from tests.support.domain.observation import draw_file
from tests.support.draws import draw_instant, draw_instants, draw_quantity
from tests.support.refused_writes import WriteRefusal, draw_long_text


def _queue_drawn_file(
    randomness: Random, *, writer: TrackedDownloadWriter, queued_at: datetime
) -> FileKey:
    """A drawn file, once ``writer`` has queued it at ``queued_at`` for a drawn target."""
    file = draw_file(randomness)
    writer.record_queued(
        file,
        target_id=draw_target_id(randomness),
        queued_at=queued_at,
    )
    return file


def _queued(file: FileKey, *, target_id: TargetId, queued_at: datetime) -> TrackedDownload:
    """``file``'s download as its queuing alone leaves it."""
    return TrackedDownload(
        file=file,
        target_id=target_id,
        state=DownloadState.QUEUED,
        queued_at=queued_at,
        completed_at=None,
        bytes_done=0,
        latest_progress_at=None,
        waiting_reason=None,
        failure_reason=None,
    )


class TrackedDownloadStoreContract(ABC):
    @pytest.fixture
    @abstractmethod
    def writer(self) -> TrackedDownloadWriter:
        """The writer of a store tracking no download yet."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> TrackedDownloadReader:
        """The reader of the writer's store."""

    @pytest.fixture
    @abstractmethod
    def write_refusal(self) -> WriteRefusal:
        """What makes the writer's store refuse every write."""

    def test_a_download_its_store_refuses_raises_store_error_and_is_not_tracked(
        self,
        *,
        randomness: Random,
        writer: TrackedDownloadWriter,
        reader: TrackedDownloadReader,
        write_refusal: WriteRefusal,
    ) -> None:
        write_refusal.refuse_writes()
        with pytest.raises(StoreError):
            writer.record_queued(
                draw_file(randomness),
                target_id=TargetId(draw_long_text(randomness)),
                queued_at=draw_instant(randomness),
            )
        assert reader.read_tracked_states() == {}

    def test_no_download_is_read_before_one_is_queued(self, reader: TrackedDownloadReader) -> None:
        assert reader.read_tracked_states() == {}
        assert reader.read_latest_seen_at_by_file() == {}

    def test_a_file_never_queued_is_not_tracked_and_has_no_target(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        _queue_drawn_file(randomness, writer=writer, queued_at=draw_instant(randomness))
        file = draw_file(randomness)
        assert reader.is_tracked(file) is False
        assert reader.read_queued_target_id(file) is None

    def test_each_queued_download_is_tracked_as_queued_for_its_target(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        target_id_by_file = {draw_file(randomness): draw_target_id(randomness) for _ in range(2)}
        for file, target_id in target_id_by_file.items():
            writer.record_queued(
                file,
                target_id=target_id,
                queued_at=draw_instant(randomness),
            )
        assert all(reader.is_tracked(file) for file in target_id_by_file)
        assert reader.read_tracked_states() == dict.fromkeys(
            target_id_by_file, DownloadState.QUEUED
        )
        assert {
            file: reader.read_queued_target_id(file) for file in target_id_by_file
        } == target_id_by_file

    def test_a_queued_download_never_listed_is_read_as_seen_when_queued(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at = draw_instant(randomness)
        file = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        assert reader.read_latest_seen_at_by_file() == {file: queued_at}

    def test_a_file_queued_again_keeps_its_row(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, queued_again_at = draw_instants(randomness, count=2)
        file, target_id = draw_file(randomness), draw_target_id(randomness)
        writer.record_queued(file, target_id=target_id, queued_at=queued_at)
        writer.set_state(file, state=DownloadState.DOWNLOADING)
        writer.record_queued(
            file,
            target_id=draw_target_id(randomness),
            queued_at=queued_again_at,
        )
        assert (
            reader.read_queued_target_id(file),
            reader.read_tracked_states(),
            reader.read_latest_seen_at_by_file(),
        ) == (target_id, {file: DownloadState.DOWNLOADING}, {file: queued_at})

    def test_set_state_moves_each_download_to_its_state(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at = draw_instant(randomness)
        downloading = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        failed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_state(downloading, state=DownloadState.DOWNLOADING)
        writer.set_state(failed, state=DownloadState.FAILED, failure_reason=FailureReason.LOST)
        assert reader.read_tracked_states() == {
            downloading: DownloadState.DOWNLOADING,
            failed: DownloadState.FAILED,
        }

    def test_an_abandoned_download_stays_tracked_without_its_failure_and_is_never_listed(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at = draw_instant(randomness)
        kept = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        abandoned = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_state(abandoned, state=DownloadState.FAILED, failure_reason=FailureReason.ERROR)
        writer.set_state(abandoned, state=DownloadState.ABANDONED)
        download = reader.read_tracked_download(abandoned.file_id)
        assert download is not None
        assert (download.state, download.failure_reason) == (DownloadState.ABANDONED, None)
        assert reader.read_tracked_states() == {
            kept: DownloadState.QUEUED,
            abandoned: DownloadState.ABANDONED,
        }
        assert reader.read_latest_seen_at_by_file() == {kept: queued_at}

    def test_a_completed_download_stays_tracked_as_completed(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, completed_at = draw_instants(randomness, count=2)
        file = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_completed(file, completed_at=completed_at)
        assert reader.is_tracked(file) is True
        assert reader.read_tracked_states() == {file: DownloadState.COMPLETED}

    def test_a_listed_download_is_read_at_its_latest_listing(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, listed_at, listed_again_at = draw_instants(randomness, count=3)
        never_listed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        listed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_state(listed, state=DownloadState.DOWNLOADING)
        for seen_at in (listed_at, listed_again_at):
            status = draw_download_status(randomness, file=listed, waiting_reason=None)
            writer.set_seen([status], seen_at=seen_at)
        assert reader.read_latest_seen_at_by_file() == {
            never_listed: queued_at,
            listed: listed_again_at,
        }

    def test_the_finished_downloads_are_left_out_of_the_latest_listings(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, completed_at = draw_instants(randomness, count=2)
        queued = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        completed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        failed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_completed(completed, completed_at=completed_at)
        writer.set_state(failed, state=DownloadState.FAILED, failure_reason=FailureReason.LOST)
        assert reader.read_latest_seen_at_by_file() == {queued: queued_at}

    def test_a_listed_file_not_tracked_stays_untracked(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        file = draw_file(randomness)
        status = draw_download_status(randomness, file=file, waiting_reason=None)
        writer.set_seen([status], seen_at=draw_instant(randomness))
        assert reader.is_tracked(file) is False
        assert reader.read_tracked_states() == {}
        assert reader.read_latest_seen_at_by_file() == {}

    def test_each_latest_listing_is_read_aware_in_utc(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, listed_at = draw_instants(randomness, count=2)
        _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        listed = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        status = draw_download_status(randomness, file=listed, waiting_reason=None)
        writer.set_seen([status], seen_at=listed_at)
        latest_seen_ats = reader.read_latest_seen_at_by_file().values()
        assert [seen_at.utcoffset() for seen_at in latest_seen_ats] == [timedelta(0)] * 2

    def test_a_file_never_queued_is_read_as_no_download(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        _queue_drawn_file(randomness, writer=writer, queued_at=draw_instant(randomness))
        assert reader.read_tracked_download(draw_file(randomness).file_id) is None

    def test_a_queued_download_is_read_by_its_file_id_as_its_queuing_left_it(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        file, target_id, queued_at = (
            draw_file(randomness),
            draw_target_id(randomness),
            draw_instant(randomness),
        )
        writer.record_queued(file, target_id=target_id, queued_at=queued_at)
        _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        assert reader.read_tracked_download(file.file_id) == _queued(
            file, target_id=target_id, queued_at=queued_at
        )

    def test_a_failed_download_is_read_with_its_failure_reason(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        file = _queue_drawn_file(randomness, writer=writer, queued_at=draw_instant(randomness))
        writer.set_state(file, state=DownloadState.FAILED, failure_reason=FailureReason.REJECTED)
        download = reader.read_tracked_download(file.file_id)
        assert download is not None
        assert (download.state, download.failure_reason) == (
            DownloadState.FAILED,
            FailureReason.REJECTED,
        )

    def test_a_completed_download_is_read_with_its_completion(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, completed_at = draw_instants(randomness, count=2)
        file = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_completed(file, completed_at=completed_at)
        download = reader.read_tracked_download(file.file_id)
        assert download is not None
        assert (download.state, download.completed_at) == (DownloadState.COMPLETED, completed_at)

    def test_a_listed_download_is_read_with_its_bytes_its_waiting_reason_and_latest_progress(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, listed_at = draw_instants(randomness, count=2)
        file = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_state(file, state=DownloadState.DOWNLOADING)
        status = draw_download_status(
            randomness,
            file=file,
            waiting_reason=WaitingReason.REMOTE_QUEUE,
            bytes_done=draw_quantity(randomness) + 1,
        )
        writer.set_seen([status], seen_at=listed_at)
        download = reader.read_tracked_download(file.file_id)
        assert download is not None
        assert (
            download.state,
            download.bytes_done,
            download.waiting_reason,
            download.latest_progress_at,
        ) == (DownloadState.DOWNLOADING, status.bytes_done, WaitingReason.REMOTE_QUEUE, listed_at)

    def test_a_download_untracked_is_read_nowhere_the_others_kept(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at = draw_instant(randomness)
        untracked = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        kept = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        writer.set_state(untracked, state=DownloadState.FAILED, failure_reason=FailureReason.LOST)
        writer.set_untracked(untracked)
        assert (
            reader.is_tracked(untracked),
            reader.read_tracked_download(untracked.file_id),
            reader.read_queued_target_id(untracked),
            reader.read_tracked_states(),
            reader.read_latest_seen_at_by_file(),
        ) == (False, None, None, {kept: DownloadState.QUEUED}, {kept: queued_at})

    def test_a_download_untracked_then_queued_again_is_read_as_its_new_queuing_left_it(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        queued_at, completed_at, queued_again_at = draw_instants(randomness, count=3)
        file = _queue_drawn_file(randomness, writer=writer, queued_at=queued_at)
        status = draw_download_status(
            randomness, file=file, waiting_reason=WaitingReason.PAUSED, bytes_done=1
        )
        writer.set_seen([status], seen_at=queued_at)
        writer.set_completed(file, completed_at=completed_at)
        writer.set_state(file, state=DownloadState.FAILED, failure_reason=FailureReason.LOST)
        writer.set_untracked(file)
        target_id = draw_target_id(randomness)
        writer.record_queued(file, target_id=target_id, queued_at=queued_again_at)
        assert reader.read_tracked_download(file.file_id) == _queued(
            file, target_id=target_id, queued_at=queued_again_at
        )
        assert reader.read_latest_seen_at_by_file() == {file: queued_again_at}

    def test_a_file_not_tracked_stays_untracked_the_others_kept(
        self, *, randomness: Random, writer: TrackedDownloadWriter, reader: TrackedDownloadReader
    ) -> None:
        kept = _queue_drawn_file(randomness, writer=writer, queued_at=draw_instant(randomness))
        never_queued = draw_file(randomness)
        writer.set_untracked(never_queued)
        assert (reader.is_tracked(never_queued), reader.read_tracked_states()) == (
            False,
            {kept: DownloadState.QUEUED},
        )
