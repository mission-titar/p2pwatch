"""The promise of ``SourceReader``."""

from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import datetime, timedelta
from random import Random
from typing import Literal, assert_never, get_args

import pytest

from p2pwatch.application.ports.driven.observation_writer import ObservationWriter
from p2pwatch.application.ports.driven.source_observation_writer import SourceObservationWriter
from p2pwatch.application.ports.driven.source_reader import SourceReader
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.known_source import KnownSource
from p2pwatch.domain.sharing_period import PeriodWindow, SharingPeriod
from p2pwatch.domain.source import SourceKey, SourceObservation, SourceRole
from p2pwatch.domain.source_history import SourceHistory, SourceNameHistory, SourceUnderName
from p2pwatch.domain.store_error import StoreError
from tests.support.domain.observation import (
    draw_file,
    draw_file_observation,
    record_drawn_observation,
)
from tests.support.domain.source import (
    draw_source_key,
    draw_source_observation,
    draw_source_observation_read_again,
)
from tests.support.draws import draw_instant, draw_instants, draw_quantities, draw_text

_EVERY_SOURCE = 100  # past the sources and the names any test records


def _known_sources(
    reader: SourceReader, *, search_text: str | None = None
) -> tuple[KnownSource, ...]:
    return reader.read_known_sources(search_text=search_text, limit=_EVERY_SOURCE, offset=0)


def _search(reader: SourceReader, *, search_text: str) -> tuple[set[SourceKey], int]:
    """The sources ``search_text`` finds, and how many ``read_source_count`` says it finds."""
    found = {known.source for known in _known_sources(reader, search_text=search_text)}
    return found, reader.read_source_count(search_text=search_text)


def _source_observation(
    randomness: Random,
    *,
    file: FileKey,
    source: SourceKey | None,
    observed_at: datetime,
    source_name: str | None = None,
    node_id: NodeId | None = None,
) -> SourceObservation:
    """A queued observation of ``source`` on ``file``, ``source_name`` and ``node_id`` drawn unless
    given."""
    return draw_source_observation(
        randomness,
        file=file,
        source=source,
        role=SourceRole.QUEUED,
        observed_at=observed_at,
        node_id=node_id,
        source_name=source_name,
    )


def _unnamed(source_observation: SourceObservation) -> SourceObservation:
    """``source_observation`` of a reading that carried no name."""
    return replace(
        source_observation, reading=replace(source_observation.reading, source_name=None)
    )


def _window(since: datetime, *, until: datetime) -> PeriodWindow:
    """From ``since`` to ``until``, a gap spanning it, so that no gap cuts a period."""
    return PeriodWindow(since=since, until=until, gap=until - since)


def _period(
    first: SourceObservation, *, last: SourceObservation, received_bytes: int = 0
) -> SharingPeriod:
    """The period of ``first``'s variant from ``first`` to ``last``."""
    reading = first.reading
    return SharingPeriod(
        file=first.file,
        source=reading.source,
        source_name=reading.source_name,
        role=first.role,
        server=None if reading.server is None else reading.server.address,
        connectable=reading.connectable,
        first_seen_at=first.observed_at,
        last_seen_at=last.observed_at,
        received_bytes=received_bytes,
        node_id=first.node_id,
    )


def _observed_file(
    randomness: Random, *, observation_writer: ObservationWriter
) -> tuple[FileKey, str]:
    """A drawn file and its best filename, the later of its two most sourced observations, once
    ``observation_writer`` has recorded them and a later one of fewer sources."""
    file = draw_file(randomness)
    fewer_sources, more_sources = draw_quantities(randomness, count=2)
    earlier, best, latest = (
        draw_file_observation(
            randomness, file=file, has_media=True, observed_at=at, source_count=source_count
        )
        for at, source_count in zip(
            draw_instants(randomness, count=3),
            (more_sources, more_sources, fewer_sources),
            strict=True,
        )
    )
    for observation in (latest, best, earlier):
        observation_writer.record_observation(observation)
    return file, best.reported_file.filename


def _source_history(
    reader: SourceReader,
    *,
    source: SourceKey,
    window: PeriodWindow,
    limit: int = _EVERY_SOURCE,
    offset: int = 0,
) -> SourceHistory | None:
    return reader.read_source_history(source.source_id, limit=limit, offset=offset, window=window)


def _name_history(
    reader: SourceReader,
    *,
    source_name: str,
    window: PeriodWindow,
    limit: int = _EVERY_SOURCE,
    offset: int = 0,
) -> SourceNameHistory | None:
    return reader.read_source_name_history(source_name, limit=limit, offset=offset, window=window)


def _drawn_window(randomness: Random) -> PeriodWindow:
    since, until = draw_instants(randomness, count=2)
    return _window(since, until=until)


type _Read = Literal["known sources", "count", "source history", "name history", "sharing periods"]


def _read(read: _Read, *, reader: SourceReader, randomness: Random) -> object:
    """``reader``'s read ``read`` names, its arguments drawn."""
    match read:
        case "known sources":
            return _known_sources(reader)
        case "count":
            return reader.read_source_count(search_text=None)
        case "source history":
            return _source_history(
                reader, source=draw_source_key(randomness), window=_drawn_window(randomness)
            )
        case "name history":
            return _name_history(
                reader, source_name=draw_text(randomness), window=_drawn_window(randomness)
            )
        case "sharing periods":
            return reader.read_sharing_periods(
                draw_file(randomness), window=_drawn_window(randomness)
            )
        case _:  # pragma: no cover
            assert_never(read)


class SourceReaderContract(ABC):
    @pytest.fixture
    @abstractmethod
    def observation_writer(self) -> ObservationWriter:
        """The writer of the observations of a catalog holding none yet."""

    @pytest.fixture
    @abstractmethod
    def source_observation_writer(self) -> SourceObservationWriter:
        """The writer of the source observations of the observation writer's catalog."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> SourceReader:
        """The reader of the writers' catalog."""

    @pytest.fixture
    @abstractmethod
    def unreadable_reader(self) -> SourceReader:
        """The reader of a catalog that cannot be read."""

    def test_a_known_source_holds_its_latest_name_its_latest_reading_and_its_file_count(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file, other_file = (
            record_drawn_observation(randomness, observation_writer=observation_writer)
            for _ in range(2)
        )
        source = draw_source_key(randomness)
        earliest_at, earlier_at, later_at, unnamed_at, latest_at = draw_instants(
            randomness, count=5
        )
        latest_named = _source_observation(
            randomness, file=file, source=source, observed_at=earliest_at
        )
        earlier_named = _source_observation(
            randomness, file=other_file, source=source, observed_at=earlier_at
        )
        unnamed = _unnamed(
            _source_observation(randomness, file=file, source=source, observed_at=unnamed_at)
        )
        # The latest reading is a variant's second observation, the latest name another's.
        source_observation_writer.record_source_observations(
            [
                unnamed,
                draw_source_observation_read_again(
                    randomness, source_observation=unnamed, observed_at=latest_at
                ),
                draw_source_observation_read_again(
                    randomness, source_observation=latest_named, observed_at=later_at
                ),
                earlier_named,
                latest_named,
            ]
        )
        assert _known_sources(reader) == (
            KnownSource(
                source=source,
                source_name=latest_named.reading.source_name,
                latest_seen_at=latest_at,
                file_count=2,
            ),
        )

    def test_a_source_never_named_is_known_without_a_name(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        source_observation = _unnamed(
            _source_observation(
                randomness, file=file, source=source, observed_at=draw_instant(randomness)
            )
        )
        source_observation_writer.record_source_observations([source_observation])
        assert _known_sources(reader) == (
            KnownSource(
                source=source,
                source_name=None,
                latest_seen_at=source_observation.observed_at,
                file_count=1,
            ),
        )

    def test_the_sources_with_a_user_hash_are_listed_last_seen_first_then_on_source_id(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        sources = [draw_source_key(randomness) for _ in range(4)]
        earlier_at, later_at = draw_instants(randomness, count=2)
        seen_at_by_source = dict(
            zip(sources, (earlier_at, later_at, earlier_at, later_at), strict=True)
        )
        by_source_id = sorted(sources, key=lambda source: source.source_id)
        listed = sorted(by_source_id, key=seen_at_by_source.__getitem__, reverse=True)
        # Against the listed order, so that an order of insertion fails it.
        source_observation_writer.record_source_observations(
            [
                _source_observation(randomness, file=file, source=None, observed_at=later_at),
                *(
                    _source_observation(
                        randomness, file=file, source=source, observed_at=seen_at_by_source[source]
                    )
                    for source in reversed(listed)
                ),
            ]
        )
        assert [known.source for known in _known_sources(reader)] == listed
        assert reader.read_source_count(search_text=None) == len(sources)

    def test_a_page_reads_at_most_its_limit_of_the_listed_sources_from_its_offset(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness, file=file, source=draw_source_key(randomness), observed_at=at
                )
                for at in draw_instants(randomness, count=7)
            ]
        )
        every_source, *pages = (
            reader.read_known_sources(search_text=None, limit=limit, offset=offset)
            for limit, offset in ((_EVERY_SOURCE, 0), (3, 0), (3, 3), (3, 6), (3, 7))
        )
        assert len(every_source) == 7
        assert pages == [every_source[:3], every_source[3:6], every_source[6:], ()]

    @pytest.mark.parametrize(
        ("search_text", "found_name", "missed_name"),
        [
            ("50%", "50%", "50"),
            ("a_b", "a_b", "axb"),
            ("a\\b", "a\\b", "ab"),
            ("ÉCOLE", "école", "écolier"),
            ("ecole", "école", "écolier"),
            ("KERORO", "Keroro", "Kero"),
            ("coeur", "Cœur", "Cœu"),
        ],
        ids=[
            "percent",
            "underscore",
            "backslash",
            "capitals",
            "no accents",
            "ascii capitals",
            "ligature",
        ],
    )
    def test_the_search_finds_a_name_holding_the_text_as_typed_case_and_accents_ignored(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
        search_text: str,
        found_name: str,
        missed_name: str,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        found, missed = draw_source_key(randomness), draw_source_key(randomness)
        observed_at = draw_instant(randomness)
        # Two variants of the found source hold the name: it is still one source found.
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=file,
                    source=source,
                    observed_at=observed_at,
                    source_name=source_name,
                )
                for source, source_name in (
                    (found, found_name),
                    (found, found_name),
                    (missed, missed_name),
                )
            ]
        )
        assert _search(reader, search_text=search_text) == ({found}, 1)

    def test_the_search_reads_every_name_a_source_carried_and_lists_what_it_finds_whole(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        search_text = draw_text(randomness)
        holding = f"{draw_text(randomness)}{search_text}{draw_text(randomness)}"
        renamed_away, still_named, other = (draw_source_key(randomness) for _ in range(3))
        earliest_at, earlier_at, latest_at = draw_instants(randomness, count=3)
        renamed_to = _source_observation(
            randomness, file=file, source=renamed_away, observed_at=latest_at
        )
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=file,
                    source=still_named,
                    observed_at=earlier_at,
                    source_name=holding,
                ),
                _source_observation(
                    randomness,
                    file=file,
                    source=renamed_away,
                    observed_at=earliest_at,
                    source_name=holding,
                ),
                renamed_to,
                _source_observation(randomness, file=file, source=other, observed_at=latest_at),
                _source_observation(
                    randomness, file=file, source=None, observed_at=latest_at, source_name=holding
                ),
            ]
        )
        assert _known_sources(reader, search_text=search_text) == (
            KnownSource(
                source=renamed_away,
                source_name=renamed_to.reading.source_name,
                latest_seen_at=latest_at,
                file_count=1,
            ),
            KnownSource(
                source=still_named, source_name=holding, latest_seen_at=earlier_at, file_count=1
            ),
        )
        assert reader.read_source_count(search_text=search_text) == 2

    @pytest.mark.parametrize(
        ("search_text", "is_found"),
        [
            ("1f2e1f2e", True),
            ("1F2E1F2E", True),
            ("1f2é1f2é", True),
            ("f2e1f2e1", False),
            ("1f2e%", False),
            ("1f_e", False),
            ("1f2e\\1f2e", False),
        ],
        ids=[
            "start",
            "capitals",
            "accents",
            "past the start",
            "percent",
            "underscore",
            "backslash",
        ],
    )
    def test_the_search_finds_the_start_of_a_user_hash_as_typed_case_and_accents_ignored(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
        search_text: str,
        is_found: bool,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = SourceKey(network=Network.ED2K, native_id="1f2e" * 8)
        observed_at = draw_instant(randomness)
        source_observation_writer.record_source_observations(
            [
                _source_observation(randomness, file=file, source=each, observed_at=observed_at)
                for each in (source, draw_source_key(randomness))
            ]
        )
        found = {source} if is_found else set()
        assert _search(reader, search_text=search_text) == (found, len(found))

    def test_a_period_joins_one_source_s_observations_by_one_node_the_latest_started_first(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        (
            since,
            first_at,
            other_at,
            elsewhere_at,
            hashless_at,
            unnamed_at,
            latest_at,
            hashless_again_at,
            until,
        ) = draw_instants(randomness, count=9)
        first = _source_observation(
            randomness, file=file, source=draw_source_key(randomness), observed_at=first_at
        )
        node_id = first.node_id
        drawn_other = _source_observation(
            randomness,
            file=file,
            source=draw_source_key(randomness),
            observed_at=other_at,
            node_id=node_id,
        )
        other_source = replace(drawn_other, reading=replace(drawn_other.reading, connectable=False))
        hashless = _source_observation(
            randomness, file=file, source=None, observed_at=hashless_at, node_id=node_id
        )
        drawn_unnamed = _source_observation(
            randomness, file=file, source=None, observed_at=unnamed_at, node_id=node_id
        )
        unnamed = replace(
            drawn_unnamed,
            reading=replace(drawn_unnamed.reading, source_name=None, server=None, connectable=None),
        )
        elsewhere = replace(first, node_id=NodeId(draw_text(randomness)), observed_at=elsewhere_at)
        latest = replace(first, observed_at=latest_at)
        hashless_again = replace(hashless, observed_at=hashless_again_at)
        # Recorded in neither order of the periods, so that an order of insertion fails it.
        source_observation_writer.record_source_observations(
            [hashless, first, unnamed, other_source, elsewhere, latest, hashless_again]
        )
        periods = reader.read_sharing_periods(file, window=_window(since, until=until))
        assert periods == (
            _period(unnamed, last=unnamed),
            _period(hashless, last=hashless_again),
            _period(elsewhere, last=elsewhere),
            _period(other_source, last=other_source),
            _period(first, last=latest),
        )
        # A `StrEnum` member equals its text: only `is` tells the role from a bare string.
        assert all(period.role is SourceRole.QUEUED for period in periods)

    def test_a_file_no_source_was_read_on_has_no_period(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file, read_file = (
            record_drawn_observation(randomness, observation_writer=observation_writer)
            for _ in range(2)
        )
        since, observed_at, until = draw_instants(randomness, count=3)
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=read_file,
                    source=draw_source_key(randomness),
                    observed_at=observed_at,
                )
            ]
        )
        assert reader.read_sharing_periods(file, window=_window(since, until=until)) == ()

    def test_a_period_holds_the_window_s_observations_alone_since_included_until_excluded(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        instants = draw_instants(randomness, count=5)
        before_at, since, inside_at, until, after_at = instants
        source_observation = _source_observation(
            randomness, file=file, source=draw_source_key(randomness), observed_at=before_at
        )
        source_observations = [replace(source_observation, observed_at=at) for at in instants]
        source_observation_writer.record_source_observations(source_observations)
        window = PeriodWindow(since=since, until=until, gap=after_at - before_at)
        assert reader.read_sharing_periods(file, window=window) == (
            _period(source_observations[1], last=source_observations[2]),
        )

    def test_a_gap_past_the_window_s_gap_cuts_a_period_and_a_gap_at_it_does_not(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        since, first_at, joined_at = draw_instants(randomness, count=3)
        gap = joined_at - first_at
        cut_at = joined_at + gap + timedelta.resolution
        # A queued source's received bytes stay the same, which is no drop.
        first = _source_observation(
            randomness, file=file, source=draw_source_key(randomness), observed_at=first_at
        )
        joined, cut, last = (
            replace(first, observed_at=at) for at in (joined_at, cut_at, cut_at + gap)
        )
        source_observation_writer.record_source_observations([first, joined, cut, last])
        window = PeriodWindow(since=since, until=last.observed_at + gap, gap=gap)
        assert reader.read_sharing_periods(file, window=window) == (
            _period(cut, last=last),
            _period(first, last=joined),
        )

    def test_a_drop_of_the_session_s_received_bytes_cuts_a_period(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        since, *instants, until = draw_instants(randomness, count=6)
        lowest, low, high, highest = draw_quantities(randomness, count=4)
        sending = draw_source_observation(
            randomness,
            file=file,
            source=draw_source_key(randomness),
            role=SourceRole.SENDING,
            observed_at=since,
        )
        first, grown, dropped, regrown = (
            draw_source_observation_read_again(
                randomness,
                source_observation=sending,
                observed_at=at,
                session_received_bytes=received_bytes,
            )
            for at, received_bytes in zip(instants, (low, highest, lowest, high), strict=True)
        )
        source_observation_writer.record_source_observations([first, grown, dropped, regrown])
        assert reader.read_sharing_periods(file, window=_window(since, until=until)) == (
            _period(dropped, last=regrown, received_bytes=high - lowest),
            _period(first, last=grown, received_bytes=highest - low),
        )

    def test_a_change_of_role_or_of_reading_cuts_a_period_even_when_the_variant_comes_back(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        since, *instants, until = draw_instants(randomness, count=7)
        source = draw_source_key(randomness)
        sending = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.SENDING, observed_at=since
        )
        standby = replace(
            sending,
            role=SourceRole.STANDBY,
            reading=replace(sending.reading, role=SourceRole.STANDBY),
        )
        read_otherwise = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.SENDING,
            observed_at=since,
            node_id=sending.node_id,
        )
        # The received bytes grow throughout, the standby reading's included.
        source_observations = [
            draw_source_observation_read_again(
                randomness,
                source_observation=variant,
                observed_at=at,
                session_received_bytes=received_bytes,
            )
            for variant, at, received_bytes in zip(
                (sending, standby, sending, read_otherwise, sending),
                instants,
                draw_quantities(randomness, count=5),
                strict=True,
            )
        ]
        source_observation_writer.record_source_observations(source_observations)
        assert reader.read_sharing_periods(file, window=_window(since, until=until)) == tuple(
            _period(source_observation, last=source_observation)
            for source_observation in reversed(source_observations)
        )

    @pytest.mark.parametrize("role", list(SourceRole))
    def test_only_a_sending_period_received_bytes_their_growth_over_it(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
        role: SourceRole,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        since, *instants, until = draw_instants(randomness, count=5)
        source_observation = draw_source_observation(
            randomness, file=file, source=draw_source_key(randomness), role=role, observed_at=since
        )
        first, middle, last = (
            draw_source_observation_read_again(
                randomness,
                source_observation=source_observation,
                observed_at=at,
                session_received_bytes=received_bytes,
            )
            for at, received_bytes in zip(
                instants, draw_quantities(randomness, count=3), strict=True
            )
        )
        source_observation_writer.record_source_observations([first, middle, last])
        growth = last.reading.session_received_bytes - first.reading.session_received_bytes
        assert reader.read_sharing_periods(file, window=_window(since, until=until)) == (
            _period(first, last=last, received_bytes=growth if role is SourceRole.SENDING else 0),
        )

    def test_a_source_history_holds_its_names_its_periods_over_every_file_and_their_filenames(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        (file, filename), (other_file, other_filename) = (
            _observed_file(randomness, observation_writer=observation_writer) for _ in range(2)
        )
        source = draw_source_key(randomness)
        name, other_name = draw_text(randomness), draw_text(randomness)
        since, queued_at, queued_again_at, sending_at, renamed_at, unnamed_at, until = (
            draw_instants(randomness, count=7)
        )
        queued = _source_observation(
            randomness, file=file, source=source, observed_at=queued_at, source_name=name
        )
        sending = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.SENDING,
            observed_at=sending_at,
            source_name=name,
        )
        renamed = _source_observation(
            randomness,
            file=other_file,
            source=source,
            observed_at=renamed_at,
            source_name=other_name,
        )
        unnamed = _unnamed(
            _source_observation(randomness, file=other_file, source=source, observed_at=unnamed_at)
        )
        queued_again = replace(queued, observed_at=queued_again_at)
        # Against the listed orders; another source and a reading without a user hash under the
        # source's name are none of its history.
        source_observation_writer.record_source_observations(
            [
                queued,
                queued_again,
                *(
                    _source_observation(
                        randomness,
                        file=file,
                        source=other,
                        observed_at=sending_at,
                        source_name=name,
                    )
                    for other in (draw_source_key(randomness), None)
                ),
                sending,
                renamed,
                unnamed,
            ]
        )
        assert _source_history(reader, source=source, window=_window(since, until=until)) == (
            SourceHistory(
                source=source,
                source_under_names=(
                    SourceUnderName(
                        source=source,
                        source_name=other_name,
                        latest_seen_at=renamed_at,
                        file_count=1,
                    ),
                    SourceUnderName(
                        source=source, source_name=name, latest_seen_at=sending_at, file_count=1
                    ),
                ),
                sharing_periods=(
                    _period(unnamed, last=unnamed),
                    _period(renamed, last=renamed),
                    _period(sending, last=sending),
                    _period(queued, last=queued_again),
                ),
                best_filename_by_file={file: filename, other_file: other_filename},
            )
        )

    def test_a_source_s_names_are_listed_last_seen_first_then_on_their_name(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        since, earlier_at, later_at, until = draw_instants(randomness, count=4)
        names = [draw_text(randomness) for _ in range(4)]
        seen_at_by_name = dict(
            zip(names, (earlier_at, later_at, earlier_at, later_at), strict=True)
        )
        listed = sorted(sorted(names), key=seen_at_by_name.__getitem__, reverse=True)
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=file,
                    source=source,
                    observed_at=seen_at_by_name[name],
                    source_name=name,
                )
                for name in reversed(listed)
            ]
        )
        source_history = _source_history(reader, source=source, window=_window(since, until=until))
        assert source_history is not None
        assert [
            source_under_name.source_name for source_under_name in source_history.source_under_names
        ] == listed

    def test_a_page_of_a_source_history_reads_at_most_its_limit_of_names_and_every_period(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        since, *instants, until = draw_instants(randomness, count=9)
        source_observations = [
            _source_observation(randomness, file=file, source=source, observed_at=at)
            for at in instants
        ]
        source_observation_writer.record_source_observations(source_observations)
        window = _window(since, until=until)
        every_name, *pages = (
            _source_history(reader, source=source, window=window, limit=limit, offset=offset)
            for limit, offset in ((_EVERY_SOURCE, 0), (3, 0), (3, 3), (3, 6), (3, 7))
        )
        assert every_name is not None
        assert len(every_name.source_under_names) == 7
        assert every_name.sharing_periods == tuple(
            _period(source_observation, last=source_observation)
            for source_observation in reversed(source_observations)
        )
        assert pages == [
            replace(every_name, source_under_names=every_name.source_under_names[start:end])
            for start, end in ((0, 3), (3, 6), (6, 7), (7, 7))
        ]

    def test_a_name_history_holds_its_sources_its_periods_without_a_user_hash_and_their_filenames(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        (file, filename), (other_file, other_filename) = (
            _observed_file(randomness, observation_writer=observation_writer) for _ in range(2)
        )
        source, other_source = draw_source_key(randomness), draw_source_key(randomness)
        name = draw_text(randomness)
        since, other_at, hashless_at, named_at, hashless_again_at, renamed_at, until = (
            draw_instants(randomness, count=7)
        )
        hashless, hashless_again = (
            _source_observation(
                randomness, file=each, source=None, observed_at=at, source_name=name
            )
            for each, at in ((file, hashless_at), (other_file, hashless_again_at))
        )
        # Against the listed orders; the source's other name, later and on another file, and
        # another name without a user hash are none of this name's history.
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=other_file,
                    source=other_source,
                    observed_at=other_at,
                    source_name=name,
                ),
                hashless,
                _source_observation(
                    randomness, file=file, source=source, observed_at=named_at, source_name=name
                ),
                hashless_again,
                _source_observation(
                    randomness, file=other_file, source=source, observed_at=renamed_at
                ),
                _source_observation(randomness, file=file, source=None, observed_at=renamed_at),
            ]
        )
        assert _name_history(reader, source_name=name, window=_window(since, until=until)) == (
            SourceNameHistory(
                source_name=name,
                sources_under_name=(
                    SourceUnderName(
                        source=source, source_name=name, latest_seen_at=named_at, file_count=1
                    ),
                    SourceUnderName(
                        source=other_source,
                        source_name=name,
                        latest_seen_at=other_at,
                        file_count=1,
                    ),
                ),
                sharing_periods=(
                    _period(hashless_again, last=hashless_again),
                    _period(hashless, last=hashless),
                ),
                best_filename_by_file={file: filename, other_file: other_filename},
            )
        )

    def test_a_name_s_sources_are_listed_last_seen_first_then_on_source_id(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        name = draw_text(randomness)
        sources = [draw_source_key(randomness) for _ in range(4)]
        since, earlier_at, later_at, until = draw_instants(randomness, count=4)
        seen_at_by_source = dict(
            zip(sources, (earlier_at, later_at, earlier_at, later_at), strict=True)
        )
        by_source_id = sorted(sources, key=lambda source: source.source_id)
        listed = sorted(by_source_id, key=seen_at_by_source.__getitem__, reverse=True)
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=file,
                    source=source,
                    observed_at=seen_at_by_source[source],
                    source_name=name,
                )
                for source in reversed(listed)
            ]
        )
        name_history = _name_history(reader, source_name=name, window=_window(since, until=until))
        assert name_history is not None
        assert [
            source_under_name.source for source_under_name in name_history.sources_under_name
        ] == listed

    def test_a_page_of_a_name_history_reads_at_most_its_limit_of_sources_and_every_period(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        name = draw_text(randomness)
        since, *instants, until = draw_instants(randomness, count=9)
        hashless = [
            _source_observation(
                randomness, file=file, source=None, observed_at=at, source_name=name
            )
            for at in instants[:2]
        ]
        source_observation_writer.record_source_observations(
            [
                *(
                    _source_observation(
                        randomness,
                        file=file,
                        source=draw_source_key(randomness),
                        observed_at=at,
                        source_name=name,
                    )
                    for at in instants
                ),
                *hashless,
            ]
        )
        window = _window(since, until=until)
        every_source, *pages = (
            _name_history(reader, source_name=name, window=window, limit=limit, offset=offset)
            for limit, offset in ((_EVERY_SOURCE, 0), (3, 0), (3, 3), (3, 6), (3, 7))
        )
        assert every_source is not None
        assert len(every_source.sources_under_name) == 7
        assert every_source.sharing_periods == tuple(
            _period(source_observation, last=source_observation)
            for source_observation in reversed(hashless)
        )
        assert pages == [
            replace(every_source, sources_under_name=every_source.sources_under_name[start:end])
            for start, end in ((0, 3), (3, 6), (6, 7), (7, 7))
        ]

    def test_a_history_reads_names_whenever_read_and_periods_over_the_window_s_observations_alone(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file, filename = _observed_file(randomness, observation_writer=observation_writer)
        other_file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source, other_source = draw_source_key(randomness), draw_source_key(randomness)
        name, earlier_name, later_name = (draw_text(randomness) for _ in range(3))
        before_at, since, inside_at, until, after_at = draw_instants(randomness, count=5)
        named, hashless = (
            _source_observation(
                randomness, file=file, source=each, observed_at=inside_at, source_name=name
            )
            for each in (source, None)
        )
        source_observation_writer.record_source_observations(
            [
                replace(named, observed_at=before_at),
                replace(hashless, observed_at=before_at),
                *(
                    _source_observation(
                        randomness,
                        file=other_file,
                        source=each,
                        observed_at=before_at,
                        source_name=each_name,
                    )
                    for each, each_name in ((source, earlier_name), (other_source, name))
                ),
                named,
                hashless,
                _source_observation(
                    randomness,
                    file=other_file,
                    source=source,
                    observed_at=after_at,
                    source_name=later_name,
                ),
                replace(hashless, observed_at=after_at),
            ]
        )
        window = _window(since, until=until)
        assert _source_history(reader, source=source, window=window) == SourceHistory(
            source=source,
            source_under_names=tuple(
                SourceUnderName(
                    source=source, source_name=each_name, latest_seen_at=at, file_count=1
                )
                for each_name, at in (
                    (later_name, after_at),
                    (name, inside_at),
                    (earlier_name, before_at),
                )
            ),
            sharing_periods=(_period(named, last=named),),
            best_filename_by_file={file: filename},
        )
        assert _name_history(reader, source_name=name, window=window) == SourceNameHistory(
            source_name=name,
            sources_under_name=tuple(
                SourceUnderName(source=each, source_name=name, latest_seen_at=at, file_count=1)
                for each, at in ((source, inside_at), (other_source, before_at))
            ),
            sharing_periods=(_period(hashless, last=hashless),),
            best_filename_by_file={file: filename},
        )

    def test_a_history_is_none_only_for_a_source_or_a_name_never_recorded(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        source_observation_writer: SourceObservationWriter,
        reader: SourceReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        name, hashless_name = draw_text(randomness), draw_text(randomness)
        observed_at, since, until = draw_instants(randomness, count=3)
        source_observation_writer.record_source_observations(
            [
                _source_observation(
                    randomness,
                    file=file,
                    source=each,
                    observed_at=observed_at,
                    source_name=each_name,
                )
                for each, each_name in ((source, name), (None, hashless_name))
            ]
        )
        # Every observation before the window: a source or a name recorded has a history all the
        # same.
        window = _window(since, until=until)
        source_under_name = SourceUnderName(
            source=source, source_name=name, latest_seen_at=observed_at, file_count=1
        )
        assert _source_history(reader, source=source, window=window) == SourceHistory(
            source=source,
            source_under_names=(source_under_name,),
            sharing_periods=(),
            best_filename_by_file={},
        )
        assert _name_history(reader, source_name=name, window=window) == SourceNameHistory(
            source_name=name,
            sources_under_name=(source_under_name,),
            sharing_periods=(),
            best_filename_by_file={},
        )
        assert _name_history(reader, source_name=hashless_name, window=window) == SourceNameHistory(
            source_name=hashless_name,
            sources_under_name=(),
            sharing_periods=(),
            best_filename_by_file={},
        )
        assert _source_history(reader, source=draw_source_key(randomness), window=window) is None
        assert _name_history(reader, source_name=draw_text(randomness), window=window) is None

    @pytest.mark.parametrize("read", get_args(_Read.__value__))
    def test_a_read_of_a_catalog_that_cannot_be_read_raises_store_error(
        self,
        *,
        randomness: Random,
        unreadable_reader: SourceReader,
        read: _Read,
    ) -> None:
        with pytest.raises(StoreError):
            _read(read, reader=unreadable_reader, randomness=randomness)
