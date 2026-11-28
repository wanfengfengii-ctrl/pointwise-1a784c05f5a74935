from studio.blank.recording import local_proposal_for_beat, reserve_managed_take
from studio.proof.samples import parse_sample_pair
from studio.record.mix import mix_program
from studio.record.provenance import freeze_take_origin, require_beat
from studio.record.takes import RecordedTake, find_take, matches_take_input, store_take
from studio.session.closing import require_open_session
from studio.session.production_store import StudioError, production_transaction, require_identifier
from studio.session.routing import binding_for_beat


PENDING = {'status': 'pending'}


def validate_take_input(payload):
    session_id = require_identifier(payload.get('session_id'), 'session_id')
    beat = require_beat(payload.get('beat'))
    samples = parse_sample_pair(payload.get('samples'))
    return session_id, beat, samples


def _record(path, session_id, beat, samples, reserved_take_id):
    with production_transaction(path) as db:
        proof_id = require_open_session(db, session_id)
        prior = find_take(db, session_id, beat)
        if prior is not None:
            if not matches_take_input(prior, samples):
                raise StudioError(409, 'take_input_conflict')
            return prior.as_dict()
        if reserved_take_id:
            # The listening authority already reserved this identity; honour it
            # so the delivery, the listen receipt and the archive all agree.
            binding = binding_for_beat(db, session_id, beat)
            origin = freeze_take_origin(session_id, beat, proof_id, binding, reserved_take_id)
            take = RecordedTake(origin, samples, mix_program(samples))
            store_take(db, take)
            return take.as_dict()
        binding = binding_for_beat(db, session_id, beat)
        origin = freeze_take_origin(session_id, beat, proof_id, binding)
        take = RecordedTake(origin, samples, mix_program(samples))
        store_take(db, take)
        return take.as_dict()


def submit_take(path, payload, peer_url=None):
    session_id, beat, samples = validate_take_input(payload)
    with production_transaction(path) as db:
        managed = local_proposal_for_beat(db, session_id, beat) is not None
        require_open_session(db, session_id)
        prior = find_take(db, session_id, beat)
        if prior is not None:
            if not matches_take_input(prior, samples):
                raise StudioError(409, 'take_input_conflict')
            return prior.as_dict()
    # Only the designated beat is adjudicated by the listening authority; every
    # other beat records normally even while that authority is unreachable.
    if not managed:
        return _record(path, session_id, beat, samples, None)
    reserved = reserve_managed_take(session_id, beat, samples.as_dict(), peer_url)
    if reserved is None:
        return PENDING
    if reserved is False:
        return _record(path, session_id, beat, samples, None)
    return _record(path, session_id, beat, samples, reserved)
