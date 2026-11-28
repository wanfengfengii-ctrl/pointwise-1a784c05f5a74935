"""Recording-studio orchestration for designated blank beats."""
from studio.blank.peer import BlankPeer
from studio.record.provenance import require_beat
from studio.session.closing import require_open_session
from studio.session.production_store import StudioError, production_transaction, require_identifier


def _peer(peer_url):
    return BlankPeer(peer_url)


def read_local_proposal(db, session_id):
    return db.execute(
        'SELECT * FROM blank_proposals WHERE session_id = ?', (session_id,),
    ).fetchone()


def local_proposal_for_beat(db, session_id, beat):
    row = read_local_proposal(db, session_id)
    if row is None or row['beat'] != str(beat):
        return None
    return row


def prepare_blank(path, payload, peer_url=None):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    beat = require_beat(payload.get('beat'))
    proposal_id = require_identifier(payload.get('proposal_id'), 'proposal_id')
    with production_transaction(path) as db:
        proof_id = require_open_session(db, session_id)
        prior = read_local_proposal(db, session_id)
        if prior is not None:
            same = (
                prior['proposal_id'] == proposal_id and prior['beat'] == str(beat)
                and prior['proof_id'] == proof_id
            )
            if not same:
                raise StudioError(409, 'proposal_conflict')
            if prior['status'] == 'ready':
                return {
                    'status': 'ready', 'session_id': session_id, 'beat': beat,
                    'proposal_id': proposal_id,
                }
        else:
            recorded = db.execute(
                'SELECT 1 FROM takes WHERE session_id = ? AND beat = ?',
                (session_id, str(beat)),
            ).fetchone()
            if recorded is not None:
                raise StudioError(409, 'beat_already_recorded')
            db.execute(
                '''INSERT INTO blank_proposals
                   (session_id, beat, proposal_id, proof_id, status)
                   VALUES (?, ?, ?, ?, ?)''',
                (session_id, str(beat), proposal_id, proof_id, 'accepted'),
            )
    result = _peer(peer_url).prepare(session_id, beat, proposal_id, proof_id)
    if result is None or result.get('status') == 'pending':
        return {'status': 'pending'}
    if result.get('status') != 'ready':
        raise StudioError(502, 'blank_peer_error')
    with production_transaction(path) as db:
        db.execute(
            "UPDATE blank_proposals SET status = 'ready' "
            'WHERE session_id = ? AND proposal_id = ?',
            (session_id, proposal_id),
        )
    return {
        'status': 'ready', 'session_id': session_id, 'beat': beat,
        'proposal_id': proposal_id,
    }


def reserve_managed_take(session_id, beat, samples, peer_url):
    """Ask the listening authority whether an actual take may own the beat.

    Returns the authoritative ``take_id`` string; ``False`` when the session has
    no blank proposal (normal take handling); ``None`` when the authority cannot
    be reached (caller answers ``pending``). Raises ``StudioError(409, ...)``
    when the beat is blank or the input differs.
    """
    result = _peer(peer_url).reserve_take(session_id, beat, samples)
    if result is None or result.get('status') == 'pending':
        return None
    status = result.get('status')
    if status == 'unmanaged':
        return False
    if status == 'taken':
        return result['take_id']
    raise StudioError(502, 'blank_peer_error')


def session_blank_status(peer_url, session_id):
    result = _peer(peer_url).session(session_id)
    if result is None:
        return None
    return result
