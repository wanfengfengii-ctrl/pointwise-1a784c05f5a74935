from dataclasses import dataclass

from studio.session.production_store import StudioError, new_identifier, require_identifier


@dataclass(frozen=True)
class SamplePair:
    left: int
    right: int

    def as_dict(self):
        return {'left': self.left, 'right': self.right}


def parse_sample_pair(value):
    if not isinstance(value, dict) or set(value) != {'left', 'right'}:
        raise StudioError(400, 'invalid_samples')
    left, right = value['left'], value['right']
    if type(left) is not int or type(right) is not int:
        raise StudioError(400, 'invalid_samples')
    return SamplePair(left, right)


def register_draft_samples(db, label, samples):
    label = require_identifier(label, 'label')
    draft_id = new_identifier('draft')
    db.execute(
        'INSERT INTO draft_samples (draft_id, label, sample_left, sample_right) '
        'VALUES (?, ?, ?, ?)',
        (draft_id, label, str(samples.left), str(samples.right)),
    )
    return draft_id


def read_draft_samples(db, draft_id):
    row = db.execute('SELECT * FROM draft_samples WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise StudioError(404, 'draft_not_found')
    return row['label'], SamplePair(int(row['sample_left']), int(row['sample_right']))
