from studio.session.cast import ChannelBinding, validate_route_binding
from studio.session.closing import require_open_session
from studio.session.production_store import StudioError, production_transaction, require_identifier


def _write_binding(db, session_id, beat, binding):
    db.execute(
        '''INSERT INTO routes (session_id, effective_beat, left_seat, right_seat)
           VALUES (?, ?, ?, ?)
           ON CONFLICT (session_id, effective_beat) DO UPDATE SET
               left_seat = excluded.left_seat, right_seat = excluded.right_seat''',
        (session_id, str(beat), binding.left, binding.right),
    )


def install_initial_binding(db, session_id, binding):
    _write_binding(db, session_id, 1, binding)


def schedule_route_change(path, payload):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    binding = validate_route_binding(payload.get('binding'))
    with production_transaction(path) as db:
        require_open_session(db, session_id)
        latest = db.execute(
            '''SELECT beat FROM takes WHERE session_id = ?
               ORDER BY length(beat) DESC, beat DESC LIMIT 1''',
            (session_id,),
        ).fetchone()
        beat = int(latest['beat']) + 1 if latest is not None else 1
        _write_binding(db, session_id, beat, binding)
        return {'session_id': session_id, 'effective_beat': beat, 'binding': binding.as_dict()}


def binding_for_beat(db, session_id, beat):
    beat_text = str(beat)
    # Positive decimal keys sort numerically by length and then by digits.
    row = db.execute(
        '''SELECT left_seat, right_seat FROM routes
           WHERE session_id = ? AND (length(effective_beat), effective_beat) <= (?, ?)
           ORDER BY length(effective_beat) DESC, effective_beat DESC LIMIT 1''',
        (session_id, len(beat_text), beat_text),
    ).fetchone()
    if row is None:
        raise StudioError(409, 'binding_unavailable')
    return ChannelBinding(row['left_seat'], row['right_seat'])
