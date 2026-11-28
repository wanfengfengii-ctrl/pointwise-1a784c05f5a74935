from dataclasses import dataclass

from studio.listen.delivery import read_confirmed_parts
from studio.record.mix import mix_retained_channels
from studio.record.provenance import TakeOrigin
from studio.session.cast import ChannelBinding


@dataclass(frozen=True)
class WindowEvidence:
    samples: tuple[int, ...]
    origins: tuple[TakeOrigin, ...]
    first_missing: int | None = None


def required_channels(binding, seat):
    return tuple(channel for channel, actor in binding.as_dict().items() if actor != seat)


def evaluate_seat_window(db, window):
    samples = []
    origins = []
    for beat in range(window.first, window.last + 1):
        parts = read_confirmed_parts(db, window.session_id, beat)
        head = parts.get('binding')
        if head is None:
            return WindowEvidence((), (), beat)
        binding = ChannelBinding(**head['binding'])
        retained = required_channels(binding, window.seat)
        if any(channel not in parts for channel in retained):
            return WindowEvidence((), (), beat)
        samples.append(mix_retained_channels(parts[channel]['sample'] for channel in retained))
        origins.append(TakeOrigin(window.session_id, beat, head['take_id'], head['proof_id'], binding))
    return WindowEvidence(tuple(samples), tuple(origins))
