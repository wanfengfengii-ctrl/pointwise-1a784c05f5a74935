"""Listening-studio authority for blank-beat eligibility, signing and adjudication."""
import json

from studio.blank.provenance import BlankOrigin
from studio.proof.samples import parse_sample_pair
from studio.record.provenance import require_beat
from studio.session.production_store import StudioError, new_identifier, require_identifier

READY = 'ready'
TAKEN = 'taken'
BLANK = 'blank'


def read_blank_row(db, session_id):
    return db.execute(
        'SELECT * FROM blank_proposals WHERE session_id = ?', (session_id,),
    ).fetchone()


def read_blank_row_by_proposal(db, proposal_id):
    return db.execute(
        'SELECT * FROM blank_proposals WHERE proposal_id = ?', (proposal_id,),
    ).fetchone()


def _ready_receipt(row):
    return {
        'status': 'ready',
        'session_id': row['session_id'],
        'beat': int(row['beat']),
        'proposal_id': row['proposal_id'],
    }


def _blank_receipt(row):
    return {'status': 'blank', 'origin': json.loads(row['origin'])}


def _status_receipt(row):
    if row['status'] == READY:
        return _ready_receipt(row)
    if row['status'] == BLANK:
        return _blank_receipt(row)
    return {
        'status': 'taken',
        'session_id': row['session_id'],
        'beat': int(row['beat']),
        'proposal_id': row['proposal_id'],
        'take_id': row['take_id'],
    }


def prepare_blank(path, payload):
    from studio.listen.store import listen_transaction
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    beat = require_beat(payload.get('beat'))
    proposal_id = require_identifier(payload.get('proposal_id'), 'proposal_id')
    proof_id = require_identifier(payload.get('proof_id'), 'proof_id')
    with listen_transaction(path) as db:
        row = read_blank_row(db, session_id)
        if row is not None:
            if (
                row['proposal_id'] == proposal_id and row['beat'] == str(beat)
                and row['proof_id'] == proof_id
            ):
                return _ready_receipt(row)
            raise StudioError(409, 'proposal_conflict')
        if db.execute(
            'SELECT 1 FROM take_heads WHERE session_id = ? AND beat = ?',
            (session_id, str(beat)),
        ).fetchone() is not None:
            raise StudioError(409, 'beat_already_recorded')
        db.execute(
            '''INSERT INTO blank_proposals
               (session_id, beat, proposal_id, proof_id, status)
               VALUES (?, ?, ?, ?, ?)''',
            (session_id, str(beat), proposal_id, proof_id, READY),
        )
        return {
            'status': 'ready', 'session_id': session_id, 'beat': beat,
            'proposal_id': proposal_id,
        }


def confirm_blank(path, payload):
    from studio.listen.store import listen_transaction
    proposal_id = require_identifier(payload.get('proposal_id'), 'proposal_id')
    request_id = require_identifier(payload.get('request_id'), 'request_id')
    with listen_transaction(path) as db:
        used = db.execute(
            'SELECT proposal_id, snapshot FROM blank_requests WHERE request_id = ?',
            (request_id,),
        ).fetchone()
        if used is not None:
            if used['proposal_id'] != proposal_id:
                raise StudioError(409, 'request_conflict')
            return json.loads(used['snapshot'])
        row = read_blank_row_by_proposal(db, proposal_id)
        if row is None:
            raise StudioError(404, 'proposal_not_found')
        if row['status'] == TAKEN:
            raise StudioError(409, 'take_won')
        if row['status'] == BLANK:
            raise StudioError(409, 'blank_already_signed')
        origin = BlankOrigin(
            row['session_id'], int(row['beat']), row['proof_id'],
            row['proposal_id'], new_identifier('blank'),
        )
        snapshot = {'status': 'blank', 'origin': origin.as_dict()}
        db.execute(
            'UPDATE blank_proposals SET status = ?, origin = ? WHERE proposal_id = ?',
            (BLANK, json.dumps(origin.as_dict(), ensure_ascii=False), proposal_id),
        )
        db.execute(
            'INSERT INTO blank_requests (request_id, proposal_id, snapshot) VALUES (?, ?, ?)',
            (request_id, proposal_id, json.dumps(snapshot, ensure_ascii=False)),
        )
        return snapshot


def reserve_take(path, payload):
    """Adjudicate an actual take against a designated beat before it is stored.

    Returns ``{'status': 'unmanaged'}`` when this session has no blank proposal
    so the recording studio proceeds with normal take handling.
    """
    from studio.listen.store import listen_transaction
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    beat = require_beat(payload.get('beat'))
    samples = parse_sample_pair(payload.get('samples'))
    with listen_transaction(path) as db:
        row = read_blank_row(db, session_id)
        if row is None or row['beat'] != str(beat):
            return {'status': 'unmanaged'}
        if row['status'] == BLANK:
            raise StudioError(409, 'blank_beat')
        key = (str(samples.left), str(samples.right))
        if row['status'] == TAKEN:
            if (row['reserved_left'], row['reserved_right']) != key:
                raise StudioError(409, 'take_input_conflict')
            return {
                'status': 'taken', 'session_id': session_id, 'beat': beat,
                'take_id': row['take_id'],
            }
        take_id = new_identifier('take')
        db.execute(
            '''UPDATE blank_proposals
               SET status = ?, take_id = ?, reserved_left = ?, reserved_right = ?
               WHERE proposal_id = ?''',
            (TAKEN, take_id, key[0], key[1], row['proposal_id']),
        )
        return {
            'status': 'taken', 'session_id': session_id, 'beat': beat,
            'take_id': take_id,
        }


def read_proposal(path, proposal_id):
    from studio.listen.store import listen_transaction
    with listen_transaction(path) as db:
        row = read_blank_row_by_proposal(db, proposal_id)
        if row is None:
            raise StudioError(404, 'proposal_not_found')
        return _status_receipt(row)


def session_status(path, session_id):
    from studio.listen.store import listen_transaction
    with listen_transaction(path) as db:
        row = read_blank_row(db, session_id)
        if row is None:
            return {'status': 'final', 'session_id': session_id, 'proposals': []}
        proposal = {
            'proposal_id': row['proposal_id'],
            'beat': int(row['beat']),
            'status': row['status'],
        }
        final = row['status'] != READY
        if row['status'] == BLANK:
            proposal['origin'] = json.loads(row['origin'])
        if row['status'] == TAKEN:
            proposal['take_id'] = row['take_id']
        return {
            'status': 'final' if final else 'ready',
            'session_id': session_id,
            'proposals': [proposal],
        }
