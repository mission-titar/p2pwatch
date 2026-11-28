"""Re-judges the whole catalog at the start when the policy changed since the last pass that
skipped no file."""

from datetime import timedelta

from p2pwatch.application.ports.driven.catalog_scan_reader import CatalogScanReader
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.policy_fingerprint_reader import PolicyFingerprintReader
from p2pwatch.application.ports.driven.policy_fingerprint_writer import PolicyFingerprintWriter
from p2pwatch.application.ports.driven.run_state_reader import RunStateReader
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.observability_dispatcher import ObservabilityDispatcher
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import ReevaluationReported, ReevaluationSummary

_SCAN_FAILED = "catalogue re-evaluation: the scan failed at %d/%d files (%s): the %d left skipped"
_FILE_FAILED = "re-evaluation failed on file=%s:%s (%s): file skipped, the pass goes on"
_FILE_BUG = "bug on file=%s:%s (%r): file skipped, the pass goes on"


class CatalogReevaluator:
    """Re-judges every catalogued file's latest observation through the shared ``FileJudge``, so
    a re-evaluation writes, wakes and dispatches as the live path does."""

    def __init__(
        self,
        *,
        policy_fingerprint: str,
        policy_fingerprint_reader: PolicyFingerprintReader,
        policy_fingerprint_writer: PolicyFingerprintWriter,
        file_judge: FileJudge,
        catalog_scan_reader: CatalogScanReader,
        progress_every_files: int,
        run_state_reader: RunStateReader,
        monotonic_clock: MonotonicClock,
        observability_dispatcher: ObservabilityDispatcher,
        node_id: NodeId,
        logger: Logger,
    ) -> None:
        self._policy_fingerprint = policy_fingerprint
        self._policy_fingerprint_reader = policy_fingerprint_reader
        self._policy_fingerprint_writer = policy_fingerprint_writer
        self._file_judge = file_judge
        self._catalog_scan_reader = catalog_scan_reader
        self._progress_every_files = progress_every_files
        self._run_state_reader = run_state_reader
        self._monotonic_clock = monotonic_clock
        self._observability_dispatcher = observability_dispatcher
        self._node_id = node_id
        self._logger = logger

    async def reevaluate_if_policy_changed(self) -> None:
        """Re-evaluates iff the stored policy fingerprint differs, stores it once a pass skipped
        no file, and notifies what it did, unless a requested shutdown stopped the pass."""
        if self._policy_fingerprint_reader.read_policy_fingerprint() == self._policy_fingerprint:
            await self._report(None)
            return
        summary = await self._reevaluate_catalog()
        if summary is None:
            return
        if summary.files_skipped == 0:  # a skipped file keeps a stale decision until a pass runs
            self._policy_fingerprint_writer.set_policy_fingerprint(self._policy_fingerprint)
        await self._report(summary)

    async def _report(self, summary: ReevaluationSummary | None) -> None:
        await self._observability_dispatcher.dispatch(
            ReevaluationReported(summary=summary, node_id=self._node_id)
        )

    async def _reevaluate_catalog(self) -> ReevaluationSummary | None:
        """Judges each file in turn, skipping one it fails on; a raise from the scan ends the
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
            if self._run_state_reader.is_shutdown_requested():
                self._logger.info(
                    "catalogue re-evaluation stopped by the shutdown at %d/%d files: the policy "
                    "fingerprint not stored, the pass runs again at the next start",
                    files_reached,
                    total,
                )
                return None
            files_reached += 1
            file = observation.reported_file.file
            try:
                rows_written += await self._file_judge.rejudge(
                    file, base_candidate=observation.reported_file.to_candidate()
                )
            except ExpectedError as error:
                self._logger.error(_FILE_FAILED, file.network, file.native_id, error)
            except Exception as error:  # a bug on one file skips it alone, the others judged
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
                    "catalogue re-evaluation: %d/%d files, %d rows written",
                    files_reached,
                    total,
                    rows_written,
                )
        return ReevaluationSummary(
            files_evaluated=files_evaluated,
            files_skipped=files_reached - files_evaluated + files_left,
            rows_written=rows_written,
        )
