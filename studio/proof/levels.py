from studio.proof.samples import SamplePair


LEVEL_MIN = -10
LEVEL_MAX = 10


def limit_level(total: int) -> int:
    return min(LEVEL_MAX, max(LEVEL_MIN, total))


def measure_levels(samples: SamplePair) -> int:
    return limit_level(samples.left + samples.right)
