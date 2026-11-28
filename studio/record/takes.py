from dataclasses import dataclass

from studio.proof.samples import SamplePair
from studio.record.provenance import TakeOrigin, take_origin_key
from studio.session.cast import ChannelBinding


@dataclass(frozen=True)
class RecordedTake:
    origin: TakeOrigin
    samples: SamplePair
    program: int

    def as_dict(self):
        return {
            'origin': self.origin.as_dict(),
            'samples': self.samples.as_dict(),
            'program': self.program,
        }


def _recorded_take(row):
    origin = TakeOrigin(
        row['session_id'], int(row['beat']), row['take_id'], row['proof_id'],
        ChannelBinding(row['left_seat'], row['right_seat']),
    )
    samples = SamplePair(int(row['sample_left']), int(row['sample_right']))
    return RecordedTake(origin, samples, row['program'])


def find_take(db, session_id, beat):
    row = db.execute(
        'SELECT * FROM takes WHERE session_id = ? AND beat = ?', (session_id, str(beat)),
    ).fetchone()
    return _recorded_take(row) if row is not None else None


def store_take(db, take):
    origin = take.origin
    identity = take_origin_key(origin.session_id, origin.beat, origin.take_id)
    db.execute(
        '''INSERT INTO takes
           (session_id, beat, take_id, proof_id, sample_left, sample_right,
            left_seat, right_seat, program)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (*identity, origin.proof_id, str(take.samples.left), str(take.samples.right),
         origin.binding.left, origin.binding.right, take.program),
    )


def matches_take_input(take, samples):
    return take.samples == samples


def list_recorded_takes(db, session_id):
    rows = db.execute(
        'SELECT * FROM takes WHERE session_id = ? ORDER BY length(beat), beat', (session_id,),
    )
    return [_recorded_take(row) for row in rows]
