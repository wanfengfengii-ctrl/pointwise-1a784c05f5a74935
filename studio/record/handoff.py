from dataclasses import dataclass
from typing import Iterator

from studio.proof.samples import SamplePair
from studio.record.provenance import TakeOrigin
from studio.record.takes import find_take
from studio.session.production_store import StudioError


@dataclass(frozen=True)
class TakeDelivery:
    origin: TakeOrigin
    program: int
    samples: SamplePair


def prepare_take_delivery(db, session_id, beat):
    take = find_take(db, session_id, beat)
    if take is None:
        raise StudioError(404, 'take_not_found')
    return TakeDelivery(take.origin, take.program, take.samples)


def iter_delivery_parts(delivery: TakeDelivery) -> Iterator[dict]:
    origin = delivery.origin
    identity = {
        'version': 1,
        'session_id': origin.session_id,
        'beat': origin.beat,
        'take_id': origin.take_id,
    }
    yield {**identity, 'kind': 'program', 'program': delivery.program}
    yield {
        **identity, 'kind': 'binding', 'proof_id': origin.proof_id,
        'binding': origin.binding.as_dict(),
    }
    for channel, sample in delivery.samples.as_dict().items():
        yield {**identity, 'kind': 'channel', 'channel': channel, 'sample': sample}
