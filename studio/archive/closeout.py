import json

from studio.archive.manifest import build_closeout_manifest
from studio.archive.program import collect_actual_program
from studio.session.closing import require_open_session, seal_recording_session
from studio.session.production_store import new_identifier, production_transaction, require_identifier


def store_closeout(db, manifest):
    archive_id = new_identifier('archive')
    snapshot = {'archive_id': archive_id, **manifest.as_dict()}
    db.execute(
        'INSERT INTO closeouts (archive_id, session_id, snapshot) VALUES (?, ?, ?)',
        (archive_id, manifest.session_id, json.dumps(snapshot, ensure_ascii=False)),
    )
    return snapshot


def find_session_closeout(db, session_id):
    row = db.execute('SELECT snapshot FROM closeouts WHERE session_id = ?', (session_id,)).fetchone()
    return json.loads(row['snapshot']) if row is not None else None


def close_session(path, payload):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    with production_transaction(path) as db:
        prior = find_session_closeout(db, session_id)
        if prior is not None:
            return prior
        proof_id = require_open_session(db, session_id)
        entries = collect_actual_program(db, session_id)
        manifest = build_closeout_manifest(session_id, proof_id, entries)
        seal_recording_session(db, session_id)
        return store_closeout(db, manifest)
