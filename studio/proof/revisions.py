from dataclasses import dataclass

from studio.proof.samples import SamplePair
from studio.session.production_store import new_identifier


@dataclass(frozen=True)
class ProofRevision:
    proof_id: str
    draft_id: str
    label: str
    samples: SamplePair
    preview: int

    def as_dict(self):
        return {
            'proof_id': self.proof_id,
            'draft_id': self.draft_id,
            'label': self.label,
            'samples': self.samples.as_dict(),
            'preview': self.preview,
        }


def _revision(row):
    return ProofRevision(
        row['proof_id'], row['draft_id'], row['label'],
        SamplePair(int(row['sample_left']), int(row['sample_right'])), row['preview'],
    )


def freeze_revision(db, draft_id, label, samples, preview):
    prior = db.execute('SELECT * FROM proof_revisions WHERE draft_id = ?', (draft_id,)).fetchone()
    if prior is not None:
        return _revision(prior)
    proof_id = new_identifier('proof')
    db.execute(
        '''INSERT INTO proof_revisions
           (proof_id, draft_id, label, sample_left, sample_right, preview)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (proof_id, draft_id, label, str(samples.left), str(samples.right), preview),
    )
    return ProofRevision(proof_id, draft_id, label, samples, preview)


def find_frozen_revision(db, proof_id):
    row = db.execute('SELECT * FROM proof_revisions WHERE proof_id = ?', (proof_id,)).fetchone()
    return _revision(row) if row is not None else None
