from dataclasses import dataclass
import json

from studio.session.production_store import StudioError, new_identifier


@dataclass(frozen=True)
class ListenReceipt:
    receipt_id: str
    session_id: str
    seat: str
    first: int
    last: int
    samples: tuple[int, ...]
    origins: tuple[dict, ...]

    def as_dict(self):
        return {
            'status': 'signed',
            'receipt_id': self.receipt_id,
            'session_id': self.session_id,
            'seat': self.seat,
            'first': self.first,
            'last': self.last,
            'samples': list(self.samples),
            'origins': list(self.origins),
        }


def sign_listen_receipt(db, window, evidence):
    if evidence.first_missing is not None:
        raise StudioError(409, 'incomplete_listen_evidence')
    receipt = ListenReceipt(
        new_identifier('receipt'), window.session_id, window.seat, window.first, window.last,
        evidence.samples, tuple(origin.as_dict() for origin in evidence.origins),
    )
    snapshot = receipt.as_dict()
    db.execute(
        '''INSERT INTO listen_receipts
           (receipt_id, session_id, seat, first_beat, last_beat, snapshot)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (receipt.receipt_id, *window.key(), json.dumps(snapshot, ensure_ascii=False)),
    )
    db.execute(
        '''DELETE FROM pending_windows
           WHERE session_id = ? AND seat = ? AND first_beat = ? AND last_beat = ?''',
        window.key(),
    )
    return snapshot


def find_window_receipt(db, window):
    row = db.execute(
        '''SELECT snapshot FROM listen_receipts
           WHERE session_id = ? AND seat = ? AND first_beat = ? AND last_beat = ?''',
        window.key(),
    ).fetchone()
    return json.loads(row['snapshot']) if row is not None else None


def read_listen_receipt(db, receipt_id):
    row = db.execute('SELECT snapshot FROM listen_receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
    if row is None:
        raise StudioError(404, 'receipt_not_found')
    return json.loads(row['snapshot'])
