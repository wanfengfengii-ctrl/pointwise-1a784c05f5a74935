import json

from studio.listen.store import listen_transaction
from studio.proof.levels import LEVEL_MAX, LEVEL_MIN
from studio.record.provenance import require_beat, take_origin_key
from studio.session.cast import CHANNELS, validate_route_binding
from studio.session.production_store import StudioError, new_identifier, require_identifier


COMMON_FIELDS = {'version', 'session_id', 'beat', 'take_id', 'kind'}
PART_FIELDS = {
    'program': {'program'},
    'binding': {'proof_id', 'binding'},
    'channel': {'channel', 'sample'},
}


def _validate_part(body):
    version = body.get('version')
    if type(version) is not int or version != 1:
        raise StudioError(400, 'invalid_delivery_version')
    session_id = require_identifier(body.get('session_id'), 'session_id')
    beat = require_beat(body.get('beat'))
    take_id = require_identifier(body.get('take_id'), 'take_id')
    kind = body.get('kind')
    if type(kind) is not str or kind not in PART_FIELDS:
        raise StudioError(400, 'invalid_delivery_kind')
    if set(body) != COMMON_FIELDS | PART_FIELDS[kind]:
        raise StudioError(400, 'invalid_delivery_fields')
    if kind == 'binding':
        require_identifier(body['proof_id'], 'proof_id')
        validate_route_binding(body['binding'])
    elif kind == 'program':
        program = body['program']
        if type(program) is not int or not LEVEL_MIN <= program <= LEVEL_MAX:
            raise StudioError(400, 'invalid_program')
    else:
        if body['channel'] not in CHANNELS or type(body['sample']) is not int:
            raise StudioError(400, 'invalid_channel_part')
    part = body['channel'] if kind == 'channel' else kind
    return take_origin_key(session_id, beat, take_id), part


def confirm_take_parts(db, identity, body):
    session_id, beat, take_id = identity
    heads = db.execute(
        '''SELECT session_id, beat, take_id FROM take_heads
           WHERE (session_id = ? AND beat = ?) OR take_id = ?''',
        identity,
    ).fetchall()
    if any(tuple(head) != identity for head in heads):
        raise StudioError(409, 'take_origin_conflict')
    if body['kind'] != 'binding':
        return
    proof = db.execute(
        'SELECT proof_id FROM take_heads WHERE session_id = ? LIMIT 1', (session_id,),
    ).fetchone()
    if proof is not None and proof['proof_id'] != body['proof_id']:
        raise StudioError(409, 'session_proof_conflict')
    if not heads:
        db.execute(
            'INSERT INTO take_heads (session_id, beat, take_id, proof_id) VALUES (?, ?, ?, ?)',
            (session_id, beat, take_id, body['proof_id']),
        )


def _delivery_receipt(delivery_id, body, part):
    return {
        'delivery_id': delivery_id,
        'session_id': body['session_id'],
        'beat': body['beat'],
        'take_id': body['take_id'],
        'part': part,
    }


def accept_delivery(path, body):
    identity, part = _validate_part(body)
    key = (*identity, part)
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True)
    with listen_transaction(path) as db:
        prior = db.execute(
            '''SELECT delivery_id, body FROM delivery_parts
               WHERE session_id = ? AND beat = ? AND take_id = ? AND part = ?''',
            key,
        ).fetchone()
        if prior is not None:
            if prior['body'] != payload:
                raise StudioError(409, 'delivery_content_conflict')
            return _delivery_receipt(prior['delivery_id'], body, part)
        confirm_take_parts(db, identity, body)
        delivery_id = new_identifier('delivery')
        db.execute(
            '''INSERT INTO delivery_parts (session_id, beat, take_id, part, delivery_id, body)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (*key, delivery_id, payload),
        )
        return _delivery_receipt(delivery_id, body, part)


def read_confirmed_parts(db, session_id, beat):
    rows = db.execute(
        '''SELECT parts.part, parts.body FROM take_heads AS head
           JOIN delivery_parts AS parts USING (session_id, beat, take_id)
           WHERE head.session_id = ? AND head.beat = ?''',
        (session_id, str(beat)),
    )
    return {row['part']: json.loads(row['body']) for row in rows}
