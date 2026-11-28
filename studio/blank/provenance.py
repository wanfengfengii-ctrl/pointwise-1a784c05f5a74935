"""Shared provenance for a formally signed blank beat."""
from dataclasses import dataclass

from studio.session.production_store import StudioError


@dataclass(frozen=True)
class BlankOrigin:
    session_id: str
    beat: int
    proof_id: str
    proposal_id: str
    blank_receipt_id: str

    def as_dict(self):
        return {
            'kind': 'blank',
            'session_id': self.session_id,
            'beat': self.beat,
            'proof_id': self.proof_id,
            'proposal_id': self.proposal_id,
            'blank_receipt_id': self.blank_receipt_id,
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or value.get('kind') != 'blank':
            raise StudioError(500, 'invalid_blank_origin')
        try:
            return cls(
                value['session_id'], value['beat'], value['proof_id'],
                value['proposal_id'], value['blank_receipt_id'],
            )
        except KeyError as error:
            raise StudioError(500, 'invalid_blank_origin') from error
