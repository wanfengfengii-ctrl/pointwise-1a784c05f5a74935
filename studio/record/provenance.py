from dataclasses import dataclass

from studio.session.cast import ChannelBinding
from studio.session.production_store import StudioError, new_identifier


@dataclass(frozen=True)
class TakeOrigin:
    session_id: str
    beat: int
    take_id: str
    proof_id: str
    binding: ChannelBinding

    def as_dict(self):
        return {
            'session_id': self.session_id,
            'beat': self.beat,
            'take_id': self.take_id,
            'proof_id': self.proof_id,
            'binding': self.binding.as_dict(),
        }


def require_beat(value, field='beat'):
    if type(value) is not int or value < 1:
        raise StudioError(400, f'invalid_{field}')
    return value


def freeze_take_origin(session_id, beat, proof_id, binding, take_id=None):
    return TakeOrigin(session_id, beat, take_id or new_identifier('take'), proof_id, binding)


def take_origin_key(session_id, beat, take_id):
    return session_id, str(beat), take_id
