from collections.abc import Iterable

from studio.proof.levels import limit_level, measure_levels
from studio.proof.samples import SamplePair


def mix_program(samples: SamplePair) -> int:
    return measure_levels(samples)


def mix_retained_channels(samples: Iterable[int]) -> int:
    return limit_level(sum(samples))
