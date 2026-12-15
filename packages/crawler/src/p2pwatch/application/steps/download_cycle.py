"""Download tracking: each round applies the operator's actions, such as a retry, lists the
client's downloads, records their states and completions, queues the new candidates, cancels what
the operator abandoned, asks for the resumes, then starts what the client does not list.

Three things in it are not obvious:

- **A completion is the client's own signal, never the bytes** (2026-09-02: 065B was stamped
  complete at 20.1 %). ``DownloadStatus.completed`` carries it.
- **A download's absence is measured on the monotonic clock** (monotonic clock spec, D7).
  ``latest_seen_at`` only carries it across a restart, clamped by ``remaining_wait``: a wall-clock
  step fails nothing.
- **A download the client does not list is started again**, once per round, until it is listed
  or the TTL fails it: a client may forget its transfers on restart.

Errors: ``ClientUnreachableError`` and a refused read skip the iteration, ``InaccessiblePathError``
on the disk measurement admits no candidate, ``StoreError`` is logged and the cycle continues;
only a round with every step done moves the downloads, as the stall watch reads them. The node
never abandons a download making no progress: only the operator does.
"""

import asyncio
from contextlib import suppress
from datetime import timedelta

from p2pwatch.application.ports.driven.download_action_reader import DownloadActionReader
from p2pwatch.application.ports.driven.download_client import DownloadClient
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.application.steps.activity_progress import ActivityProgress
from p2pwatch.application.steps.download_action_applier import DownloadActionApplier
from p2pwatch.application.steps.download_decider import DownloadDecider
from p2pwatch.application.steps.download_starter import DownloadStarter
from p2pwatch.application.steps.download_tracker import DownloadTracker
from p2pwatch.application.steps.job import Job
from p2pwatch.domain.client_errors import ClientUnreachableError, ReadRejectedError
from p2pwatch.domain.identifiers import ClientName
from p2pwatch.domain.inaccessible_path_error import InaccessiblePathError
from p2pwatch.domain.store_error import StoreError
from p2pwatch.domain.wake_subject import WakeSubject
from p2pwatch.domain.watched_activity import WatchedDownloads

# A read the client refuses is the daemon unavailable.
_UNAVAILABLE = (ClientUnreachableError, ReadRejectedError)


class DownloadCycle(Job):
    """Tracks the client's downloads, one round per iteration: the first at once, each next one
    after ``poll_interval_seconds`` or as soon as a download decision or an action wakes it."""

    def __init__(
        self,
        *,
        client_name: ClientName,
        download_client: DownloadClient,
        download_action_applier: DownloadActionApplier,
        download_action_reader: DownloadActionReader,
        download_tracker: DownloadTracker,
        download_decider: DownloadDecider,
        download_starter: DownloadStarter,
        activity_progress: ActivityProgress,
        poll_interval_seconds: float,
        monotonic_clock: MonotonicClock,
        waker: Waker,
        logger: Logger,
    ) -> None:
        self._client_name = client_name
        self._download_client = download_client
        self._download_action_applier = download_action_applier
        self._download_action_reader = download_action_reader
        self._download_tracker = download_tracker
        self._download_decider = download_decider
        self._download_starter = download_starter
        self._activity_progress = activity_progress
        self._downloads = WatchedDownloads(client_name=client_name)
        self._poll_interval = timedelta(seconds=poll_interval_seconds)
        self._monotonic_clock = monotonic_clock
        self._waker = waker
        self._logger = logger
        self._iteration_taken = False

    def __str__(self) -> str:
        return f"download tracking {self._client_name}"

    async def wait_for_next_iteration(self) -> None:
        """Returns at once before the first iteration, then after the poll interval, the download
        wake or an action recorded, whichever comes first."""
        if not self._iteration_taken:
            return
        sleep = asyncio.ensure_future(self._monotonic_clock.sleep(self._poll_interval))
        wake = asyncio.ensure_future(self._waker.wait(WakeSubject.DOWNLOAD))
        action = asyncio.ensure_future(self._download_action_reader.wait_until_action_recorded())
        try:
            await asyncio.wait({sleep, wake, action}, return_when=asyncio.FIRST_COMPLETED)
        finally:  # whichever has not ended is cancelled, each at the shutdown
            for task in (sleep, wake, action):
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    async def run_once(self) -> None:
        """Takes one download round: absorbs an unavailable client and a store failure; a refused
        password or a bug leaves the iteration.

        Two distinct error DOCTRINES (anti-starvation):

        - An unavailable client (``ClientUnreachableError`` from step 0, a cancel, a resume or
          ``start_unlisted``; on the read, also a refused read, ``ReadRejectedError``) = dead
          client → ABORT the iteration ("a dead client makes everything fail"). We skip the
          rest; the next iteration retries.
        - ``StoreError`` (persistence failure, NO client I/O) → ISOLATED PER STEP: a store
          failure in one step must NOT starve the others. Each step that can raise
          ``StoreError`` is wrapped separately (log + ``continue`` to the next step).
          ``start_unlisted`` re-reads ``read_tracked_states`` FRESHLY, so it runs even if an
          upstream step partially failed. "NEVER abandon a download making no progress": the
          1→2→3→4 order is preserved, each step is best-effort.

        The stores are sync → a cancellation (the shutdown, the time limit) lands at the network
        ``await``, never mid-write.

        A ``ClientUnreachableError`` here does NOT dispatch ``ClientUnreachable``, unlike the
        searches: the event is theirs. Download tracking is single-client, so its
        ``client=...`` label would say nothing, and its counter is shared with the search workers.
        The unavailability is handled by the next cycle's retry + the warning log. Intentional
        asymmetry.
        """
        try:
            if await self._round():
                self._activity_progress.record_progress(self._downloads)
        finally:  # a round that raised waits the poll interval before the next one too
            self._iteration_taken = True

    async def _round(self) -> bool:
        """Takes the round's steps in order; returns whether each was done, its every write
        passed included."""
        # The operator's actions first: they change rows alone, a client down holds none.
        actions_taken = self._download_action_applier.apply_pending_actions()
        # Step 0 - SNAPSHOT: client I/O → unreachable or refused = dead daemon = ABORT.
        try:
            listed_statuses = await self._download_client.downloads()
        except _UNAVAILABLE as error:
            self._logger.warning(
                "download daemon unreachable (%s): iteration skipped, retry", error
            )
            return False
        listed_files = frozenset(status.file for status in listed_statuses)
        # Clamped at 0: a nascent download (total not known yet) must not invent free space.
        outstanding_bytes = sum(
            max(status.size_bytes - status.bytes_done, 0) for status in listed_statuses
        )
        # Steps 1, 2 and 2b - STATES, COMPLETIONS, PRESENCE + LOSS: only StoreError, isolated.
        done = self._download_tracker.track(listed_statuses) and actions_taken
        # Step 3 - CANDIDATES: no client I/O; a refused measure admits nothing, the cycle goes on.
        try:
            self._download_decider.queue_new_candidates(
                outstanding_bytes, listed_files=listed_files
            )
        except StoreError as error:
            self._logger.error(
                "download candidates store failure (%s): step skipped, continues", error
            )
            done = False
        except InaccessiblePathError as error:
            # A missing or unreadable output mount: refuse to admit anything rather than take
            # down the crawler, which also catalogues. Conservative, loud, and retried next cycle.
            self._logger.error(
                "output directory unmeasurable (%s): no candidate admitted, retry", error
            )
            done = False
        # Step 3b - CANCEL: client I/O → ClientUnreachableError = dead daemon = ABORT, as for the
        # start; a refused cancel is logged and tried again at the next round.
        try:
            await self._download_action_applier.cancel_abandoned(listed_statuses)
        except ClientUnreachableError as error:
            self._logger.warning(
                "download daemon unreachable (%s): iteration skipped, retry", error
            )
            return False
        except StoreError as error:
            self._logger.error("download cancel store failure (%s): step skipped, continues", error)
            done = False
        # Step 3c - RESUME: client I/O as the cancel's; a resume not asked stays pending.
        try:
            await self._download_action_applier.resume_pending()
        except ClientUnreachableError as error:
            self._logger.warning(
                "download daemon unreachable (%s): iteration skipped, retry", error
            )
            return False
        except StoreError as error:
            self._logger.error("download resume store failure (%s): step skipped, continues", error)
            done = False
        # Step 4 - START: client I/O → ClientUnreachableError = dead daemon = ABORT. Re-reads
        # ``read_tracked_states`` FRESHLY, so it runs even if step 3 partially failed.
        try:
            await self._download_starter.start_unlisted(listed_files)
        except ClientUnreachableError as error:
            self._logger.warning(
                "download daemon unreachable (%s): iteration skipped, retry", error
            )
            return False
        except StoreError as error:
            self._logger.error("download start store failure (%s): step skipped, retry", error)
            return False
        return done
