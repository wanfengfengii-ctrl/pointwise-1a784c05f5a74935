import json

from studio.listen.receipts import read_listen_receipt
from studio.session.production_store import StudioError


def read_program_archive(db, archive_id):
    row = db.execute('SELECT snapshot FROM closeouts WHERE archive_id = ?', (archive_id,)).fetchone()
    if row is None:
        raise StudioError(404, 'archive_not_found')
    return json.loads(row['snapshot'])


def read_saved_deliverable(db, kind, identifier):
    if kind == 'archives':
        return read_program_archive(db, identifier)
    if kind == 'receipts':
        return read_listen_receipt(db, identifier)
    raise StudioError(404, 'deliverable_not_found')
