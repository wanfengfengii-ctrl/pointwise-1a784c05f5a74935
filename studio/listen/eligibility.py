from dataclasses import dataclass
import json

from studio.listen.delivery import read_confirmed_parts
from studio.record.mix import mix_retained_channels
from studio.record.provenance import TakeOrigin
from studio.session.cast import ChannelBinding


@dataclass(frozen=True)
class WindowEvidence:
    samples: tuple[int, ...]
    origins: tuple[dict, ...]
    first_missing: int | None = None


def required_channels(binding, seat):
    return tuple(channel for channel, actor in binding.as_dict().items() if actor != seat)


def signed_blank_origins(db, session_id):
    rows = db.execute(
        "SELECT origin FROM blank_proposals WHERE session_id = ? AND status = 'blank'",
        (session_id,),
    ).fetchall()
    return {json.loads(row['origin'])['beat']: json.loads(row['origin']) for row in rows}


def proposal_status(db, session_id):
    row = db.execute(
        'SELECT beat, status FROM blank_proposals WHERE session_id = ?', (session_id,),
    ).fetchone()
    return (int(row['beat']), row['status']) if row is not None else (None, None)


def _blank_for_beat(blanks, beat):
    return blanks.get(beat)


def evaluate_seat_window(db, window):
    samples = []
    origins = []
    blanks = signed_blank_origins(db, window.session_id)
    designated_beat, designated_status = proposal_status(db, window.session_id)
    for beat in range(window.first, window.last + 1):
        blank = _blank_for_beat(blanks, beat)
        if beat == designated_beat and designated_status == 'ready':
            # The designated beat is not yet finally adjudicated (neither a
            # signed blank nor a reserved take), so this window must wait.
            return WindowEvidence((), (), beat)
        parts = read_confirmed_parts(db, window.session_id, beat)
        head = parts.get('binding')
        if blank is not None:
            # A formally signed blank cannot coexist with a take, so it wins the
            # beat unless a take head also exists (which adjudication forbids).
            if head is not None:
                return WindowEvidence((), (), beat)
            samples.append(0)
            origins.append(dict(blank))
            continue
        if head is None:
            return WindowEvidence((), (), beat)
        binding = ChannelBinding(**head['binding'])
        retained = required_channels(binding, window.seat)
        if any(channel not in parts for channel in retained):
            return WindowEvidence((), (), beat)
        samples.append(mix_retained_channels(parts[channel]['sample'] for channel in retained))
        origins.append(TakeOrigin(
            window.session_id, beat, head['take_id'], head['proof_id'], binding,
        ).as_dict())
    return WindowEvidence(tuple(samples), tuple(origins))
