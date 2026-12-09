from dataclasses import replace
from random import Random

from p2pwatch.domain.source import SourceObservation, SourceRole
from tests.support.domain.observation import draw_file
from tests.support.domain.source import (
    draw_source_key,
    draw_source_observation,
    draw_source_observation_read_again,
)
from tests.support.draws import draw_instant


def _drawn(seed: int) -> SourceObservation:
    randomness = Random(seed)
    return draw_source_observation(
        randomness,
        file=draw_file(randomness),
        source=draw_source_key(randomness),
        role=SourceRole.QUEUED,
        observed_at=draw_instant(randomness),
    )


def test_a_drawn_observation_keeps_what_its_test_relates() -> None:
    randomness = Random(0)
    file, source = draw_file(randomness), draw_source_key(randomness)
    observed_at = draw_instant(randomness)
    first = draw_source_observation(
        randomness, file=file, source=source, role=SourceRole.SENDING, observed_at=observed_at
    )
    source_observation = draw_source_observation(
        randomness,
        file=file,
        source=None,
        role=SourceRole.STANDBY,
        observed_at=observed_at,
        node_id=first.node_id,
        source_name=first.reading.source_name,
    )
    assert (first.reading.source, first.role, first.reading.role) == (
        source,
        SourceRole.SENDING,
        SourceRole.SENDING,
    )
    assert (
        source_observation.file,
        source_observation.observed_at,
        source_observation.node_id,
    ) == (file, observed_at, first.node_id)
    assert (source_observation.reading.source, source_observation.reading.source_name) == (
        None,
        first.reading.source_name,
    )


def test_an_observation_read_again_is_its_variant_at_its_instant_with_drawn_received_bytes() -> (
    None
):
    randomness = Random(0)
    source_observation = _drawn(1)
    observed_at = draw_instant(randomness)
    again = draw_source_observation_read_again(
        randomness, source_observation=source_observation, observed_at=observed_at
    )
    assert again == replace(
        source_observation,
        reading=replace(
            source_observation.reading, session_received_bytes=again.reading.session_received_bytes
        ),
        observed_at=observed_at,
    )


def test_an_observation_read_again_keeps_the_received_bytes_it_is_given() -> None:
    randomness = Random(0)
    source_observation = _drawn(1)
    observed_at = draw_instant(randomness)
    again = draw_source_observation_read_again(
        randomness,
        source_observation=source_observation,
        observed_at=observed_at,
        session_received_bytes=7,
    )
    assert again == replace(
        source_observation,
        reading=replace(source_observation.reading, session_received_bytes=7),
        observed_at=observed_at,
    )


def test_the_same_seed_draws_the_same_observation() -> None:
    assert _drawn(7) == _drawn(7)
