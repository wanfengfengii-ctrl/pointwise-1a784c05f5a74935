from contextlib import closing, contextmanager
import sqlite3


LISTEN_SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS take_heads (
    session_id TEXT NOT NULL,
    beat TEXT NOT NULL,
    take_id TEXT NOT NULL UNIQUE,
    proof_id TEXT NOT NULL,
    PRIMARY KEY (session_id, beat)
);
CREATE TABLE IF NOT EXISTS delivery_parts (
    session_id TEXT NOT NULL,
    beat TEXT NOT NULL,
    take_id TEXT NOT NULL,
    part TEXT NOT NULL CHECK (part IN ('program', 'binding', 'left', 'right')),
    delivery_id TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL,
    PRIMARY KEY (session_id, beat, take_id, part)
);
CREATE TABLE IF NOT EXISTS pending_windows (
    session_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    first_beat TEXT NOT NULL,
    last_beat TEXT NOT NULL,
    first_missing TEXT NOT NULL,
    PRIMARY KEY (session_id, seat, first_beat, last_beat)
);
CREATE TABLE IF NOT EXISTS listen_receipts (
    receipt_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    first_beat TEXT NOT NULL,
    last_beat TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    UNIQUE (session_id, seat, first_beat, last_beat)
);
CREATE TABLE IF NOT EXISTS blank_proposals (
    session_id TEXT PRIMARY KEY,
    beat TEXT NOT NULL,
    proposal_id TEXT NOT NULL UNIQUE,
    proof_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ready', 'taken', 'blank')),
    take_id TEXT,
    reserved_left TEXT,
    reserved_right TEXT,
    origin TEXT
);
CREATE TABLE IF NOT EXISTS blank_requests (
    request_id TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL,
    snapshot TEXT NOT NULL
);
COMMIT;
'''


def connect_listen_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def initialize_listen_store(path):
    with closing(connect_listen_store(path)) as db:
        db.executescript(LISTEN_SCHEMA)


@contextmanager
def listen_transaction(path):
    with closing(connect_listen_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db


def save_pending_window(db, session_id, seat, first, last, missing):
    db.execute(
        '''INSERT INTO pending_windows (session_id, seat, first_beat, last_beat, first_missing)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (session_id, seat, first_beat, last_beat) DO UPDATE SET
               first_missing = excluded.first_missing''',
        (session_id, seat, str(first), str(last), str(missing)),
    )
