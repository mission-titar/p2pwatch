"""Evaluates the whole catalog again at each start, so that every decision follows the current
policy."""

from datetime import timedelta

from p2pwatch.application.ports.driven.catalog_scan_reader import CatalogScanReader
from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.steps.file_evaluator import FileEvaluator
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import ReevaluationReported, ReevaluationSummary

_SCAN_FAILED = "reevaluation: the scan failed at %d/%d files (%s): the %d left skipped"
_FILE_FAILED = "reevaluation failed on file=%s:%s (%s): file skipped, the pass goes on"
_FILE_BUG = "bug on file=%s:%s (%r): file skipped, the pass goes on"


class CatalogReevaluator:
    """Evaluates every catalogued file's latest observation again through the shared
    ``FileEvaluator``, so a re-evaluation writes, wakes and dispatches as the live path does."""

    def __init__(
        self,
        *,
        file_evaluator: FileEvaluator,
        catalog_scan_reader: CatalogScanReader,
        progress_every_files: int,
        shutdown_request_reader: ShutdownRequestReader,
        monotonic_clock: MonotonicClock,
        event_dispatcher: EventDispatcher,
        node_id: NodeId,
        logger: Logger,
    ) -> None:
        self._file_evaluator = file_evaluator
        self._catalog_scan_reader = catalog_scan_reader
        self._progress_every_files = progress_every_files
        self._shutdown_request_reader = shutdown_request_reader
        self._monotonic_clock = monotonic_clock
        self._event_dispatcher = event_dispatcher
        self._node_id = node_id
        self._logger = logger

    async def reevaluate(self) -> None:
        """Evaluates every file again and notifies what the pass did, unless a requested shutdown
        stopped it; an unchanged policy writes nothing, since only a changed decision is."""
        summary = await self._reevaluate_catalog()
        if summary is not None:
            self._event_dispatcher.dispatch(
                ReevaluationReported(summary=summary, node_id=self._node_id)
            )

    async def _reevaluate_catalog(self) -> ReevaluationSummary | None:
        """Evaluates each file in turn, skipping one it fails on; a raise from the scan ends the
        pass, the files left skipped; a requested shutdown stops it, and gives ``None``."""
        total = self._catalog_scan_reader.read_file_count()
        files_reached = 0
        files_evaluated = 0
        files_left = 0
        rows_written = 0
        bugs = 0
        observations = self._catalog_scan_reader.iter_latest_observations()
        while True:
            try:
                observation = next(observations)
            except StopIteration:
                break
            except ExpectedError as error:
                files_left = total - files_reached
                self._logger.error(_SCAN_FAILED, files_reached, total, error, files_left)
                break
            except Exception as error:  # a bug of the scan, whose generator a raise finishes too
                files_left = total - files_reached
                self._logger.exception(
                    _SCAN_FAILED, files_reached, total, error, files_left, error=error
                )
                break
            # Yields the loop, so a signal's or the webui's request lands before the next file.
            await self._monotonic_clock.sleep(timedelta(0))
            if self._shutdown_request_reader.is_shutdown_requested():
                self._logger.info(
                    "reevaluation stopped by the shutdown at %d/%d files: the pass "
                    "runs again at the next start",
                    files_reached,
                    total,
                )
                return None
            files_reached += 1
            file = observation.reported_file.file
            try:
                rows_written += await self._file_evaluator.evaluate(
                    file, base_candidate=observation.reported_file.to_candidate()
                )
            except ExpectedError as error:
                self._logger.error(_FILE_FAILED, file.network, file.native_id, error)
            except Exception as error:  # a bug on one file skips it alone, the others evaluated
                bugs += 1
                if bugs == 1:  # one trace: the next bugs are likely the same
                    self._logger.exception(
                        _FILE_BUG, file.network, file.native_id, error, error=error
                    )
                else:
                    self._logger.error(_FILE_BUG, file.network, file.native_id, error)
            else:
                files_evaluated += 1
            if files_reached % self._progress_every_files == 0:
                self._logger.info(
                    "reevaluation: %d/%d files, %d rows written",
                    files_reached,
                    total,
                    rows_written,
                )
        return ReevaluationSummary(
            files_evaluated=files_evaluated,
            files_skipped=files_reached - files_evaluated + files_left,
            rows_written=rows_written,
        )
