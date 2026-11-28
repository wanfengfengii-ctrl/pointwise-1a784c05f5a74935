from dataclasses import dataclass

from studio.session.production_store import StudioError


ACTOR_SEATS = ('甲', '乙')
CHANNELS = ('left', 'right')


@dataclass(frozen=True)
class ChannelBinding:
    left: str
    right: str

    def as_dict(self):
        return {'left': self.left, 'right': self.right}


def validate_route_binding(value):
    if not isinstance(value, dict) or set(value) != set(CHANNELS):
        raise StudioError(400, 'invalid_binding')
    if any(value[channel] not in ACTOR_SEATS for channel in CHANNELS):
        raise StudioError(400, 'invalid_binding')
    return ChannelBinding(value['left'], value['right'])


def validate_initial_cast(value):
    binding = validate_route_binding(value)
    if binding.left == binding.right:
        raise StudioError(400, 'incomplete_initial_cast')
    return binding
