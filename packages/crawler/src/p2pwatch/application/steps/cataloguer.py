"""The cataloguer, the per-observation pipeline: record → delegate to the file evaluator (spec §4).

APPLICATION circle (orchestration spec §4): writes through the ``ObservationWriter`` and hands the
file to ``FileEvaluator``, doing no I/O itself. For EACH observation (spec §4):

1. ``record_observation`` ALWAYS (periodic re-observation is the goal, spec §3/§6).
2. ``FileEvaluator.evaluate`` (``file_evaluator.py``) does the rest: evaluate via the pure
   engine, compare against the latest known decision, and append (or retract) + dispatch + wake
   only on a genuine change. Identical decision, or a file that was never matched and still
   isn't → no write, no dispatch, no wake.

The stores are SYNCHRONOUS, called DIRECTLY (spec §3: sub-ms, no ``to_thread`` in the
MVP; accepted consequence: DB writes are de facto serialized on the event loop).
A ``StoreError`` (a PORT's error type, never an adapter's) on ONE observation is
LOGGED and ABSORBED here: ``catalog`` returns ``None`` and the cycle continues (spec §7) - a
single corrupt/failed obs does not bring down the whole sweep, but the failure stays
VISIBLE (``error``-level log, so a persistent failure gets noticed).
"""

from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.observation_writer import ObservationWriter
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.file_evaluator import FileEvaluator
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.observability.events import ObservationRecorded
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.store_error import StoreError


class Cataloguer:
    """Records each reported file as an observation, then has the file evaluated again."""

    def __init__(
        self,
        *,
        observation_writer: ObservationWriter,
        file_evaluator: FileEvaluator,
        event_dispatcher: EventDispatcher,
        wall_clock: WallClock,
        node_id: NodeId,
        logger: Logger,
    ) -> None:
        self._observation_writer = observation_writer
        self._file_evaluator = file_evaluator
        self._event_dispatcher = event_dispatcher
        self._wall_clock = wall_clock
        self._node_id = node_id
        self._logger = logger

    async def catalog(
        self,
        reported_file: ReportedFile,
        *,
        client_name: ClientName,
        channel: Channel,
    ) -> int | None:
        """Process ONE observation. Returns the number of decision rows written (0..N), ``None``
        for a file not recorded.

        Dispatches ``ObservationRecorded`` (always), one ``DecisionsRecorded`` when a row was
        written. A ``StoreError`` is absorbed (log + ``None``), the cycle continues."""
        try:
            self._observation_writer.record_observation(
                FileObservation(
                    reported_file=reported_file,
                    observed_at=self._wall_clock.now(),
                    node_id=self._node_id,
                )
            )
            self._event_dispatcher.dispatch(
                ObservationRecorded(client_name=client_name, channel=channel)
            )
            return await self._file_evaluator.evaluate(
                reported_file.file, base_candidate=reported_file.to_candidate()
            )
        except StoreError as error:
            self._logger.error(
                "persistence failed on file=%s:%s (%s): observation skipped, cycle continues",
                reported_file.file.network,
                reported_file.file.native_id,
                error,
            )
            return None
