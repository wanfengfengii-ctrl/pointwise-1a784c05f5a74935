from dataclasses import dataclass

from studio.listen.eligibility import evaluate_seat_window
from studio.listen.receipts import find_window_receipt, sign_listen_receipt
from studio.listen.store import listen_transaction, save_pending_window
from studio.record.provenance import require_beat
from studio.session.cast import ACTOR_SEATS
from studio.session.production_store import StudioError, require_identifier


@dataclass(frozen=True)
class ListenWindow:
    session_id: str
    seat: str
    first: int
    last: int

    def key(self):
        return self.session_id, self.seat, str(self.first), str(self.last)


def validate_listen_window(payload):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    seat = payload.get('seat')
    if seat not in ACTOR_SEATS:
        raise StudioError(400, 'invalid_seat')
    first = require_beat(payload.get('first'), 'first')
    last = require_beat(payload.get('last'), 'last')
    if first > last:
        raise StudioError(400, 'invalid_window')
    return ListenWindow(session_id, seat, first, last)


def request_listen_window(path, payload):
    window = validate_listen_window(payload)
    with listen_transaction(path) as db:
        prior = find_window_receipt(db, window)
        if prior is not None:
            return prior
        evidence = evaluate_seat_window(db, window)
        if evidence.first_missing is None:
            return sign_listen_receipt(db, window, evidence)
        save_pending_window(db, window.session_id, window.seat, window.first, window.last, evidence.first_missing)
        return {
            'status': 'pending',
            'session_id': window.session_id,
            'seat': window.seat,
            'first': window.first,
            'last': window.last,
            'first_missing': evidence.first_missing,
        }
