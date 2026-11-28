from contextlib import closing
import json
from pathlib import Path
from queue import Queue
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from studio.session.http_service import json_request, relay_take_delivery


ROOT = Path(__file__).resolve().parents[1]
INITIAL_BINDING = {'left': '甲', 'right': '乙'}
SWAPPED_BINDING = {'left': '乙', 'right': '甲'}


def report_scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    report = {
        'case_id': case_id,
        'input': inputs,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': paths,
        'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)


class LocalStudio:
    def __init__(self, path):
        self.paths = {role: Path(path) / f'{role}.sqlite' for role in ('recording', 'listening')}
        self.processes = {}
        self.urls = {}

    def __enter__(self):
        try:
            self.start('recording')
            self.start('listening')
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def start(self, role):
        if role in self.processes:
            raise RuntimeError(f'{role} is already running')
        process = subprocess.Popen(
            [sys.executable, '-B', '-m', 'studio.session.http_service', role,
             '--db', str(self.paths[role]), '--port', '0'],
            cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding='utf-8',
        )
        self.processes[role] = process
        ready = Queue(maxsize=1)
        reader = Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            prefix, port = ready.get(timeout=15).strip().split()
            if prefix != 'READY' or not port.isdecimal() or int(port) <= 0:
                raise RuntimeError(f'{role} did not report a listening port')
            self.urls[role] = f'http://127.0.0.1:{port}'
        except BaseException:
            self.stop(role)
            raise

    def stop(self, role):
        self.urls.pop(role, None)
        process = self.processes.pop(role, None)
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        finally:
            process.stdout.close()

    def restart(self, role):
        self.stop(role)
        self.start(role)

    def close(self):
        for role in tuple(self.processes):
            self.stop(role)

    def call(self, role, path, body=None, status=200):
        actual_status, result = json_request(self.urls[role] + path, body)
        if actual_status != status:
            raise AssertionError(f'{role} {path}: expected HTTP {status}, got {actual_status} {result}')
        return result

    def record(self, path, body=None, status=200):
        return self.call('recording', path, body, status)

    def receiver(self, path, body=None, status=200):
        return self.call('listening', path, body, status)

    def open_show(self, label='晚班电车', initial_binding=None):
        proof = self.record('/proofs', {'label': label, 'samples': {'left': 8, 'right': 8}})
        return self.record('/sessions', {
            'proof_id': proof['proof_id'],
            'binding': INITIAL_BINDING if initial_binding is None else initial_binding,
        })

    def take(self, session_id, beat, left, right, status=200):
        return self.record('/takes', {
            'session_id': session_id, 'beat': beat, 'samples': {'left': left, 'right': right},
        }, status)

    def route(self, session_id, binding=SWAPPED_BINDING, status=200):
        return self.record('/routes', {'session_id': session_id, 'binding': binding}, status)

    def parts(self, take):
        origin = take['origin']
        session_id, beat = origin['session_id'], origin['beat']
        result = self.record(f'/sessions/{session_id}/takes/{beat}/delivery')
        return {part.get('channel', part['kind']): part for part in result['parts']}

    def send(self, part, status=200):
        return self.receiver('/deliveries', part, status)

    def relay(self, session_id, beat, parts=None):
        return relay_take_delivery(self.urls['recording'], self.urls['listening'], session_id, beat, parts)

    def listen(self, session_id, seat, first, last, status=200):
        return self.receiver('/listen', {'session_id': session_id, 'seat': seat, 'first': first, 'last': last}, status)

    def archive(self, session_id, status=200):
        return self.record('/closeouts', {'session_id': session_id}, status)

    def blank_prepare(self, session_id, beat, proposal_id, status=200):
        return self.record(
            '/blank-beats/prepare',
            {'session_id': session_id, 'beat': beat, 'proposal_id': proposal_id},
            status,
        )

    def blank_confirm(self, proposal_id, request_id, status=200):
        return self.receiver(
            '/blank-beats/confirm',
            {'proposal_id': proposal_id, 'request_id': request_id},
            status,
        )

    def blank_proposal(self, proposal_id, status=200):
        return self.receiver('/blank-beats/' + proposal_id, status=status)

    def blank_session(self, session_id, status=200):
        return self.receiver('/blank-beats/session/' + session_id, status=status)

    def port(self, role):
        return int(self.urls[role].rsplit(':', 1)[1])

    def read_archive(self, archive_id, status=200):
        return self.record(f'/archives/{archive_id}', status=status)

    def read_receipt(self, receipt_id, status=200):
        return self.receiver(f'/receipts/{receipt_id}', status=status)

    def rows(self, role, sql, parameters=()):
        with closing(sqlite3.connect(self.paths[role])) as db:
            return db.execute(sql, parameters).fetchall()


class StudioTestCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='yuqiao-test-'))
        self.studio = self.enterContext(LocalStudio(directory))
