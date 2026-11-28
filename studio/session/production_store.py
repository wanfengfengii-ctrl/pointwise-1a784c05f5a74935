from contextlib import closing, contextmanager
import sqlite3
from uuid import uuid4


class StudioError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def new_identifier(prefix):
    return f'{prefix}_{uuid4().hex}'


def require_identifier(value, field):
    if type(value) is not str or not value.strip():
        raise StudioError(400, f'invalid_{field}')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise StudioError(400, f'invalid_{field}') from error
    return value


PRODUCTION_SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS draft_samples (
    draft_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    sample_left TEXT NOT NULL,
    sample_right TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proof_revisions (
    proof_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL UNIQUE REFERENCES draft_samples,
    label TEXT NOT NULL,
    sample_left TEXT NOT NULL,
    sample_right TEXT NOT NULL,
    preview INTEGER NOT NULL CHECK (preview BETWEEN -10 AND 10)
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    proof_id TEXT NOT NULL REFERENCES proof_revisions,
    initial_left TEXT NOT NULL,
    initial_right TEXT NOT NULL,
    sealed INTEGER NOT NULL DEFAULT 0 CHECK (sealed IN (0, 1))
);
CREATE TABLE IF NOT EXISTS routes (
    session_id TEXT NOT NULL REFERENCES sessions,
    effective_beat TEXT NOT NULL,
    left_seat TEXT NOT NULL,
    right_seat TEXT NOT NULL,
    PRIMARY KEY (session_id, effective_beat)
);
CREATE TABLE IF NOT EXISTS takes (
    session_id TEXT NOT NULL REFERENCES sessions,
    beat TEXT NOT NULL,
    take_id TEXT NOT NULL UNIQUE,
    proof_id TEXT NOT NULL REFERENCES proof_revisions,
    sample_left TEXT NOT NULL,
    sample_right TEXT NOT NULL,
    left_seat TEXT NOT NULL,
    right_seat TEXT NOT NULL,
    program INTEGER NOT NULL CHECK (program BETWEEN -10 AND 10),
    PRIMARY KEY (session_id, beat)
);
CREATE INDEX IF NOT EXISTS take_beat_order
    ON takes (session_id, length(beat), beat);
CREATE INDEX IF NOT EXISTS route_beat_order
    ON routes (session_id, length(effective_beat), effective_beat);
CREATE TABLE IF NOT EXISTS closeouts (
    archive_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL UNIQUE REFERENCES sessions,
    snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS blank_proposals (
    session_id TEXT PRIMARY KEY REFERENCES sessions,
    beat TEXT NOT NULL,
    proposal_id TEXT NOT NULL UNIQUE,
    proof_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'ready', 'taken')),
    take_id TEXT
);
COMMIT;
'''


def connect_production_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_production_store(path):
    with closing(connect_production_store(path)) as db:
        db.executescript(PRODUCTION_SCHEMA)


@contextmanager
def production_transaction(path):
    with closing(connect_production_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db
