"""Recording-studio side transport to the listening studio's blank-beat endpoints.

This module deliberately does not import ``studio.session.http_service`` so that
the service layer can import it without a cycle.
"""
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

from studio.session.production_store import StudioError


def _json_request(method, url, payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request = Request(url, data=data, headers={'Content-Type': 'application/json'}, method=method)
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read()
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        return response.status, body


class BlankPeer:
    """Best-effort client for the configured listening studio.

    ``None`` means the peer could not be reached or gave no usable answer, so
    callers can answer ``pending`` without inventing a terminal decision.
    """

    def __init__(self, base_url):
        self.base_url = base_url

    def _request(self, method, path, payload=None):
        if not self.base_url:
            return None
        try:
            status, body = _json_request(method, f'{self.base_url}{path}', payload)
        except (URLError, TimeoutError, OSError, ValueError):
            return None
        if status == 200:
            return body
        if status == 202:
            return {'status': 'pending'}
        if isinstance(body, dict) and 'error' in body:
            raise StudioError(status, body['error'])
        return None

    def prepare(self, session_id, beat, proposal_id, proof_id):
        return self._request('POST', '/blank-beats/prepare', {
            'session_id': session_id,
            'beat': beat,
            'proposal_id': proposal_id,
            'proof_id': proof_id,
        })

    def reserve_take(self, session_id, beat, samples):
        return self._request('POST', '/blank-beats/reserve-take', {
            'session_id': session_id,
            'beat': beat,
            'samples': samples,
        })

    def proposal(self, proposal_id):
        return self._request('GET', '/blank-beats/' + quote(proposal_id, safe=''))

    def session(self, session_id):
        return self._request('GET', '/blank-beats/session/' + quote(session_id, safe=''))
