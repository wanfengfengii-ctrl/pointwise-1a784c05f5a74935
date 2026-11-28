import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from studio.archive.closeout import close_session
from studio.archive.retrieval import read_saved_deliverable
from studio.blank.listening import (
    confirm_blank, prepare_blank as prepare_blank_listening, read_proposal,
    reserve_take, session_status,
)
from studio.blank.recording import prepare_blank as prepare_blank_recording
from studio.listen.delivery import accept_delivery
from studio.listen.store import connect_listen_store, initialize_listen_store
from studio.listen.window import request_listen_window
from studio.proof.preview import freeze_draft, submit_draft, submit_proof
from studio.proof.revisions import find_frozen_revision
from studio.record.handoff import iter_delivery_parts, prepare_take_delivery
from studio.record.intake import submit_take
from studio.record.provenance import require_beat
from studio.session.opening import load_session, open_session
from studio.session.production_store import StudioError, connect_production_store, initialize_production_store
from studio.session.routing import schedule_route_change


RECORDING_POST = {
    '/proofs/drafts': submit_draft,
    '/proofs/freeze': freeze_draft,
    '/proofs': submit_proof,
    '/sessions': open_session,
    '/routes': schedule_route_change,
    '/takes': submit_take,
    '/closeouts': close_session,
    '/blank-beats/prepare': prepare_blank_recording,
}
LISTENING_POST = {
    '/deliveries': accept_delivery,
    '/listen': request_listen_window,
    '/blank-beats/prepare': prepare_blank_listening,
    '/blank-beats/confirm': confirm_blank,
    '/blank-beats/reserve-take': reserve_take,
}
PART_NAMES = ('program', 'binding', 'left', 'right')
MAX_JSON_BODY = 65536
# Handlers that need the configured peer studio and therefore receive its URL.
PEER_HANDLERS = {
    submit_take, close_session, prepare_blank_recording,
}


def _unique_json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def _path_beat(value):
    try:
        if value.isascii() and value.isdecimal():
            return require_beat(int(value))
    except ValueError as error:
        raise StudioError(400, 'invalid_beat') from error
    raise StudioError(400, 'invalid_beat')


class StudioRequestHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, format, *args):
        pass

    def _read_json(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
            if not 0 < length <= MAX_JSON_BODY:
                raise ValueError('Invalid body length')
            payload = json.loads(self.rfile.read(length).decode('utf-8'), object_pairs_hook=_unique_json_fields)
        except (ValueError, RecursionError) as error:
            raise StudioError(400, 'invalid_json') from error
        if not isinstance(payload, dict):
            raise StudioError(400, 'expected_json_object')
        return payload

    def _write_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _post(self):
        path = urlsplit(self.path).path
        handlers = RECORDING_POST if self.server.role == 'recording' else LISTENING_POST
        handler = handlers.get(path)
        if handler is None:
            raise StudioError(404, 'route_not_found')
        body = self._read_json()
        if handler in PEER_HANDLERS:
            result = handler(self.server.db_path, body, self.server.peer_url)
        else:
            result = handler(self.server.db_path, body)
        status = 202 if isinstance(result, dict) and result.get('status') == 'pending' else 200
        return status, result

    def _get_recording(self, segments):
        with closing(connect_production_store(self.server.db_path)) as db:
            match segments:
                case ['proofs', proof_id]:
                    proof = find_frozen_revision(db, proof_id)
                    if proof is None:
                        raise StudioError(404, 'proof_not_found')
                    return proof.as_dict()
                case ['sessions', session_id]:
                    return load_session(db, session_id)
                case ['sessions', session_id, 'takes', beat, 'delivery']:
                    delivery = prepare_take_delivery(db, session_id, _path_beat(beat))
                    return {'parts': list(iter_delivery_parts(delivery))}
                case ['archives', archive_id]:
                    return read_saved_deliverable(db, 'archives', archive_id)
        raise StudioError(404, 'route_not_found')

    def _get(self):
        segments = urlsplit(self.path).path.removeprefix('/').split('/')
        if self.server.role == 'recording':
            return 200, self._get_recording(segments)
        if len(segments) == 2 and segments[0] == 'receipts':
            with closing(connect_listen_store(self.server.db_path)) as db:
                return 200, read_saved_deliverable(db, 'receipts', segments[1])
        if len(segments) == 2 and segments[0] == 'blank-beats':
            return 200, read_proposal(self.server.db_path, segments[1])
        if len(segments) == 3 and segments[:2] == ['blank-beats', 'session']:
            return 200, session_status(self.server.db_path, segments[2])
        raise StudioError(404, 'route_not_found')

    def _run(self, endpoint):
        try:
            status, payload = endpoint()
        except StudioError as error:
            status, payload = error.status, {'error': error.code}
        except sqlite3.Error:
            status, payload = 500, {'error': 'storage_failure'}
        self._write_json(status, payload)

    def do_POST(self):
        self._run(self._post)

    def do_GET(self):
        self._run(self._get)


class StudioHTTPServer(ThreadingHTTPServer):
    def __init__(self, role, db_path, port, peer_url=None):
        self.role = role
        self.db_path = db_path
        self.peer_url = peer_url
        super().__init__(('127.0.0.1', port), StudioRequestHandler)


def _serve(role, db_path, port, peer_url=None):
    with StudioHTTPServer(role, db_path, port, peer_url) as server:
        print(f'READY {server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def serve_recording(db_path, port=0, peer_url=None):
    initialize_production_store(db_path)
    _serve('recording', db_path, port, peer_url)


def serve_listening(db_path, port=0, peer_url=None):
    initialize_listen_store(db_path)
    _serve('listening', db_path, port, peer_url)


def json_request(url, payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request = Request(url, data=data, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def _request_ok(url, payload=None):
    try:
        status, result = json_request(url, payload)
    except (URLError, TimeoutError, ValueError) as error:
        raise StudioError(502, 'studio_endpoint_unavailable') from error
    if status != 200:
        raise StudioError(status, result['error'])
    return result


def relay_take_delivery(recording_url, listening_url, session_id, beat, parts=None):
    selected = set(PART_NAMES if parts is None else parts)
    if not selected <= set(PART_NAMES):
        raise StudioError(400, 'invalid_relay_part')
    session = quote(session_id, safe='')
    delivery = _request_ok(f'{recording_url}/sessions/{session}/takes/{require_beat(beat)}/delivery')
    results = []
    for body in delivery['parts']:
        if body.get('channel', body['kind']) in selected:
            results.append(_request_ok(f'{listening_url}/deliveries', body))
    return results


def _port(value):
    port = int(value)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError('port must be between 0 and 65535')
    return port


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local recording and listening services')
    commands = parser.add_subparsers(dest='role', required=True)
    for role, serve in [('recording', serve_recording), ('listening', serve_listening)]:
        command = commands.add_parser(role)
        command.add_argument('--db', required=True)
        command.add_argument('--port', type=_port, default=0)
        command.add_argument('--peer-url')
        command.set_defaults(serve=serve)
    relay = commands.add_parser('relay')
    relay.add_argument('--recording-port', type=_port, required=True)
    relay.add_argument('--listening-port', type=_port, required=True)
    relay.add_argument('--session-id', required=True)
    relay.add_argument('--beat', type=int, required=True)
    relay.add_argument('--part', choices=PART_NAMES, action='append')
    args = parser.parse_args(argv)
    if args.role != 'relay':
        args.serve(args.db, args.port, getattr(args, 'peer_url', None))
        return 0
    try:
        result = relay_take_delivery(
            f'http://127.0.0.1:{args.recording_port}', f'http://127.0.0.1:{args.listening_port}',
            args.session_id, args.beat, args.part,
        )
    except StudioError as error:
        parser.exit(1, f'{error.status} {error.code}\n')
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
