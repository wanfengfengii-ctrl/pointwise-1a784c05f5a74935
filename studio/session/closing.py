from studio.session.production_store import StudioError


def require_open_session(db, session_id):
    row = db.execute(
        'SELECT proof_id, sealed FROM sessions WHERE session_id = ?', (session_id,),
    ).fetchone()
    if row is None:
        raise StudioError(404, 'session_not_found')
    if row['sealed']:
        raise StudioError(409, 'session_sealed')
    return row['proof_id']


def seal_recording_session(db, session_id):
    updated = db.execute(
        'UPDATE sessions SET sealed = 1 WHERE session_id = ? AND sealed = 0', (session_id,),
    )
    if updated.rowcount != 1:
        raise StudioError(409, 'session_cannot_be_sealed')
