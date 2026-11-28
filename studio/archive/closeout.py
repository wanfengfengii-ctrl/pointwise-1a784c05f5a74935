import json

from studio.archive.manifest import build_closeout_manifest
from studio.archive.program import collect_actual_program
from studio.blank.recording import session_blank_status
from studio.session.closing import require_open_session, seal_recording_session
from studio.session.production_store import (
    new_identifier, production_transaction, require_identifier,
)

POSTPONED = {'status': 'pending'}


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


def _resolve_blank_origins(db, session_id, status):
    """Return the blank origins once every designated beat is final, else None.

    ``None`` means closeout must stay open: the beat is still undecided, or it
    was adjudicated to a take that has not actually been stored yet.
    """
    if status is None or status.get('status') != 'final':
        return None
    origins = []
    for proposal in status.get('proposals', []):
        if proposal['status'] == 'blank':
            origins.append(proposal['origin'])
        elif proposal['status'] == 'taken':
            stored = db.execute(
                'SELECT 1 FROM takes WHERE session_id = ? AND beat = ?',
                (session_id, str(proposal['beat'])),
            ).fetchone()
            if stored is None:
                return None
        else:
            return None
    return origins


def close_session(path, payload, peer_url=None):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    with production_transaction(path) as db:
        prior = find_session_closeout(db, session_id)
        if prior is not None:
            return prior
        require_open_session(db, session_id)
        has_designated = db.execute(
            'SELECT 1 FROM blank_proposals WHERE session_id = ?', (session_id,),
        ).fetchone() is not None
        blank_origins = ()
        if has_designated:
            status = session_blank_status(peer_url, session_id)
            resolved = _resolve_blank_origins(db, session_id, status)
            if resolved is None:
                return POSTPONED
            blank_origins = resolved
        proof_id = require_open_session(db, session_id)
        entries = collect_actual_program(db, session_id, blank_origins)
        manifest = build_closeout_manifest(session_id, proof_id, entries)
        seal_recording_session(db, session_id)
        return store_closeout(db, manifest)
