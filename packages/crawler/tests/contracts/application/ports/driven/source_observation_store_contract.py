"""The promise of the ``SourceObservationReader`` and ``SourceObservationWriter`` pair."""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import replace
from random import Random

import pytest

from p2pwatch.application.ports.driven.observation_writer import ObservationWriter
from p2pwatch.application.ports.driven.source_observation_reader import SourceObservationReader
from p2pwatch.application.ports.driven.source_observation_writer import SourceObservationWriter
from p2pwatch.domain.source import LatestSourceObservation, SourceObservation, SourceRole
from p2pwatch.domain.store_error import StoreError
from tests.support.domain.observation import record_drawn_observation
from tests.support.domain.source import (
    draw_source_key,
    draw_source_observation,
    draw_source_observation_read_again,
    draw_source_reading,
)
from tests.support.draws import draw_instants
from tests.support.refused_writes import WriteRefusal, draw_long_text


def _latest_source_observation(source_observation: SourceObservation) -> LatestSourceObservation:
    return LatestSourceObservation(
        role=source_observation.role,
        observed_at=source_observation.observed_at,
        session_received_bytes=source_observation.reading.session_received_bytes,
    )


def _in_time_order(
    source_observations: Iterable[LatestSourceObservation],
) -> list[LatestSourceObservation]:
    """The port leaves the order of the earlier observations unstated."""
    return sorted(
        source_observations, key=lambda source_observation: source_observation.observed_at
    )


class SourceObservationStoreContract(ABC):
    @pytest.fixture
    @abstractmethod
    def observation_writer(self) -> ObservationWriter:
        """The writer of the observations of the writer's catalog."""

    @pytest.fixture
    @abstractmethod
    def writer(self) -> SourceObservationWriter:
        """The writer of a catalog holding no observation and no source observation yet."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> SourceObservationReader:
        """The reader of the writer's catalog."""

    @pytest.fixture
    @abstractmethod
    def write_refusal(self) -> WriteRefusal:
        """What makes the writer's catalog refuse every write."""

    def test_observations_their_catalog_refuses_raise_store_error_and_are_none_written(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
        write_refusal: WriteRefusal,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        observed_at, before = draw_instants(randomness, count=2)
        source_observation = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.SENDING,
            observed_at=observed_at,
            source_name=draw_long_text(randomness),
        )
        write_refusal.refuse_writes()
        with pytest.raises(StoreError):
            writer.record_source_observations([source_observation])
        assert (
            reader.read_earlier_source_observations(
                source, before=before, node_id=source_observation.node_id
            )
            == ()
        )

    @pytest.mark.parametrize("role", list(SourceRole), ids=str)
    def test_an_observation_is_read_back_as_its_source_s_latest(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
        role: SourceRole,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        since, observed_at, before = draw_instants(randomness, count=3)
        source_observation = draw_source_observation(
            randomness, file=file, source=source, role=role, observed_at=observed_at
        )
        writer.record_source_observations([source_observation])
        reading = draw_source_reading(randomness, source=source, role=None)
        assert reader.read_latest_source_observation(
            file, reading=reading, since=since, before=before, node_id=source_observation.node_id
        ) == _latest_source_observation(source_observation)
        assert reader.read_earlier_source_observations(
            source, before=before, node_id=source_observation.node_id
        ) == (_latest_source_observation(source_observation),)

    def test_an_observation_of_a_reading_in_a_passing_state_is_read_back_with_its_carried_role(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        since, observed_at, before = draw_instants(randomness, count=3)
        source_observation = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.QUEUED, observed_at=observed_at
        )
        writer.record_source_observations(
            [replace(source_observation, reading=replace(source_observation.reading, role=None))]
        )
        reading = draw_source_reading(randomness, source=source, role=None)
        assert reader.read_latest_source_observation(
            file, reading=reading, since=since, before=before, node_id=source_observation.node_id
        ) == _latest_source_observation(source_observation)

    def test_the_latest_observation_is_the_newest_of_the_source_s_variants_not_the_last_recorded(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        earliest_at, earlier_at, later_at, before = draw_instants(randomness, count=4)
        first = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.NOTHING_NEW,
            observed_at=earliest_at,
        )
        latest = draw_source_observation_read_again(
            randomness, source_observation=first, observed_at=later_at
        )
        other_variant = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.SENDING,
            observed_at=earlier_at,
            node_id=first.node_id,
        )
        writer.record_source_observations([other_variant, latest, first])
        reading = draw_source_reading(randomness, source=source, role=None)
        assert reader.read_latest_source_observation(
            file, reading=reading, since=earliest_at, before=before, node_id=first.node_id
        ) == _latest_source_observation(latest)

    def test_the_latest_observation_is_read_from_since_included_to_before_excluded(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        earlier_at, between_at, later_at = draw_instants(randomness, count=3)
        earlier = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.QUEUED, observed_at=earlier_at
        )
        later = draw_source_observation_read_again(
            randomness, source_observation=earlier, observed_at=later_at
        )
        writer.record_source_observations([earlier, later])
        reading = draw_source_reading(randomness, source=source, role=None)
        assert reader.read_latest_source_observation(
            file, reading=reading, since=earlier_at, before=later_at, node_id=earlier.node_id
        ) == _latest_source_observation(earlier)
        assert (
            reader.read_latest_source_observation(
                file, reading=reading, since=between_at, before=later_at, node_id=earlier.node_id
            )
            is None
        )

    def test_a_source_without_a_user_hash_is_its_name_among_those_without_one(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        named_at, identified_at, other_named_at, before = draw_instants(randomness, count=4)
        named = draw_source_observation(
            randomness, file=file, source=None, role=SourceRole.SENDING, observed_at=named_at
        )
        identified = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.NOTHING_NEW,
            observed_at=identified_at,
            node_id=named.node_id,
            source_name=named.reading.source_name,
        )
        other_named = draw_source_observation(
            randomness,
            file=file,
            source=None,
            role=SourceRole.STANDBY,
            observed_at=other_named_at,
            node_id=named.node_id,
        )
        writer.record_source_observations([named, identified, other_named])
        renamed = draw_source_reading(randomness, source=source, role=None)
        same_name = draw_source_reading(
            randomness, source=None, role=None, source_name=named.reading.source_name
        )
        unknown_name = draw_source_reading(randomness, source=None, role=None)
        latest_source_observations = [
            reader.read_latest_source_observation(
                file, reading=reading, since=named_at, before=before, node_id=named.node_id
            )
            for reading in (renamed, same_name, unknown_name)
        ]
        assert latest_source_observations == [
            _latest_source_observation(identified),
            _latest_source_observation(named),
            None,
        ]

    def test_the_latest_observation_is_this_source_s_on_this_file_by_this_node_only(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file, other_file = (
            record_drawn_observation(randomness, observation_writer=observation_writer)
            for _ in range(2)
        )
        source = draw_source_key(randomness)
        since, on_other_file_at, of_other_source_at, by_other_node_at, before = draw_instants(
            randomness, count=5
        )
        on_other_file = draw_source_observation(
            randomness,
            file=other_file,
            source=source,
            role=SourceRole.SENDING,
            observed_at=on_other_file_at,
        )
        of_other_source = draw_source_observation(
            randomness,
            file=file,
            source=draw_source_key(randomness),
            role=SourceRole.QUEUED,
            observed_at=of_other_source_at,
            node_id=on_other_file.node_id,
        )
        by_other_node = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.NOTHING_NEW,
            observed_at=by_other_node_at,
        )
        writer.record_source_observations([on_other_file, of_other_source, by_other_node])
        reading = draw_source_reading(randomness, source=source, role=None)
        latest_source_observations = [
            reader.read_latest_source_observation(
                file, reading=reading, since=since, before=before, node_id=node_id
            )
            for node_id in (on_other_file.node_id, by_other_node.node_id)
        ]
        assert latest_source_observations == [None, _latest_source_observation(by_other_node)]

    def test_the_earlier_observations_are_the_latest_of_each_of_the_source_s_variants_before_before(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        earliest_at, earlier_at, later_at, before, latest_at = draw_instants(randomness, count=5)
        first = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.NOTHING_NEW,
            observed_at=earliest_at,
        )
        latest_before = draw_source_observation_read_again(
            randomness, source_observation=first, observed_at=later_at
        )
        other_variant = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.STANDBY,
            observed_at=earlier_at,
            node_id=first.node_id,
        )
        at_before = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.QUEUED,
            observed_at=before,
            node_id=first.node_id,
        )
        writer.record_source_observations(
            [
                first,
                latest_before,
                other_variant,
                at_before,
                draw_source_observation_read_again(
                    randomness, source_observation=first, observed_at=latest_at
                ),
            ]
        )
        assert _in_time_order(
            reader.read_earlier_source_observations(source, before=before, node_id=first.node_id)
        ) == [_latest_source_observation(other_variant), _latest_source_observation(latest_before)]

    def test_the_earlier_observations_are_the_source_s_on_every_file_by_this_node_only(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file, other_file = (
            record_drawn_observation(randomness, observation_writer=observation_writer)
            for _ in range(2)
        )
        source = draw_source_key(randomness)
        on_file_at, on_other_file_at, of_other_source_at, by_other_node_at, before = draw_instants(
            randomness, count=5
        )
        on_file = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.SENDING, observed_at=on_file_at
        )
        on_other_file = draw_source_observation(
            randomness,
            file=other_file,
            source=source,
            role=SourceRole.QUEUED,
            observed_at=on_other_file_at,
            node_id=on_file.node_id,
        )
        of_other_source = draw_source_observation(
            randomness,
            file=file,
            source=draw_source_key(randomness),
            role=SourceRole.QUEUED,
            observed_at=of_other_source_at,
            node_id=on_file.node_id,
        )
        by_other_node = draw_source_observation(
            randomness,
            file=file,
            source=source,
            role=SourceRole.NOTHING_NEW,
            observed_at=by_other_node_at,
        )
        writer.record_source_observations([on_file, on_other_file, of_other_source, by_other_node])
        assert _in_time_order(
            reader.read_earlier_source_observations(source, before=before, node_id=on_file.node_id)
        ) == [_latest_source_observation(on_file), _latest_source_observation(on_other_file)]
        assert reader.read_earlier_source_observations(
            source, before=before, node_id=by_other_node.node_id
        ) == (_latest_source_observation(by_other_node),)

    def test_a_node_has_observations_before_an_instant_once_one_of_them_is_before_it(
        self,
        *,
        randomness: Random,
        observation_writer: ObservationWriter,
        writer: SourceObservationWriter,
        reader: SourceObservationReader,
    ) -> None:
        file = record_drawn_observation(randomness, observation_writer=observation_writer)
        source = draw_source_key(randomness)
        earlier_at, observed_at, later_at = draw_instants(randomness, count=3)
        by_other_node = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.QUEUED, observed_at=earlier_at
        )
        source_observation = draw_source_observation(
            randomness, file=file, source=source, role=SourceRole.STANDBY, observed_at=observed_at
        )
        assert not reader.has_source_observations_before(
            later_at, node_id=source_observation.node_id
        )
        writer.record_source_observations([by_other_node, source_observation])
        assert [
            reader.has_source_observations_before(observed_at, node_id=source_observation.node_id),
            reader.has_source_observations_before(later_at, node_id=source_observation.node_id),
            reader.has_source_observations_before(observed_at, node_id=by_other_node.node_id),
        ] == [False, True, True]
