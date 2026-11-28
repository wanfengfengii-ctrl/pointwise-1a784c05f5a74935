from studio.proof.revisions import find_frozen_revision
from studio.session.cast import ChannelBinding, validate_initial_cast
from studio.session.production_store import StudioError, new_identifier, production_transaction, require_identifier
from studio.session.routing import install_initial_binding


def open_session(path, payload):
    proof_id = require_identifier(payload.get('proof_id'), 'proof_id')
    binding = validate_initial_cast(payload.get('binding'))
    with production_transaction(path) as db:
        if find_frozen_revision(db, proof_id) is None:
            raise StudioError(409, 'proof_not_frozen')
        session_id = new_identifier('session')
        db.execute(
            'INSERT INTO sessions (session_id, proof_id, initial_left, initial_right) '
            'VALUES (?, ?, ?, ?)',
            (session_id, proof_id, binding.left, binding.right),
        )
        install_initial_binding(db, session_id, binding)
        return load_session(db, session_id)


def load_session(db, session_id):
    row = db.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise StudioError(404, 'session_not_found')
    return {
        'session_id': row['session_id'],
        'proof_id': row['proof_id'],
        'initial_binding': ChannelBinding(row['initial_left'], row['initial_right']).as_dict(),
        'sealed': bool(row['sealed']),
    }
