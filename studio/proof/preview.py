from studio.proof.levels import measure_levels
from studio.proof.revisions import freeze_revision
from studio.proof.samples import parse_sample_pair, read_draft_samples, register_draft_samples
from studio.session.production_store import production_transaction, require_identifier


def build_proof_preview(samples):
    return measure_levels(samples)


def submit_draft(path, payload):
    samples = parse_sample_pair(payload.get('samples'))
    preview = build_proof_preview(samples)
    with production_transaction(path) as db:
        draft_id = register_draft_samples(db, payload.get('label'), samples)
    return {'draft_id': draft_id, 'preview': preview}


def freeze_draft(path, payload):
    draft_id = require_identifier(payload.get('draft_id'), 'draft_id')
    with production_transaction(path) as db:
        label, samples = read_draft_samples(db, draft_id)
        revision = freeze_revision(db, draft_id, label, samples, build_proof_preview(samples))
        return revision.as_dict()


def submit_proof(path, payload):
    label = require_identifier(payload.get('label'), 'label')
    samples = parse_sample_pair(payload.get('samples'))
    preview = build_proof_preview(samples)
    with production_transaction(path) as db:
        draft_id = register_draft_samples(db, label, samples)
        return freeze_revision(db, draft_id, label, samples, preview).as_dict()
