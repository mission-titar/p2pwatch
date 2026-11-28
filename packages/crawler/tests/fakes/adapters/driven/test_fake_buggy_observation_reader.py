from random import Random

from tests.fakes.adapters.driven.fake_buggy_observation_reader import FakeBuggyObservationReader
from tests.fakes.adapters.driven.fake_observation_reader import FakeObservationReader
from tests.support.domain.observation import draw_file, draw_file_observation


def test_the_latest_observation_is_the_other_reader_s() -> None:
    randomness = Random(0)
    file = draw_file(randomness)
    observation = draw_file_observation(randomness, file=file, has_media=False)
    reader = FakeObservationReader(observations={file.native_id: observation})

    buggy_reader = FakeBuggyObservationReader(reader, buggy_files=frozenset({file.native_id}))

    assert buggy_reader.read_latest_observation(file) == observation
