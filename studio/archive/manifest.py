from dataclasses import dataclass

from studio.archive.program import ProgramEntry
from studio.record.provenance import TakeOrigin
from studio.session.production_store import StudioError


@dataclass(frozen=True)
class CloseoutManifest:
    session_id: str
    proof_id: str
    beats: tuple[int, ...]
    program: tuple[int, ...]
    origins: tuple[TakeOrigin, ...]

    def as_dict(self):
        return {
            'session_id': self.session_id,
            'proof_id': self.proof_id,
            'beats': list(self.beats),
            'program': list(self.program),
            'origins': [origin.as_dict() for origin in self.origins],
        }


def validate_manifest_alignment(manifest):
    if not len(manifest.beats) == len(manifest.program) == len(manifest.origins):
        raise StudioError(500, 'archive_alignment_failure')
    previous_beat = 0
    for beat, origin in zip(manifest.beats, manifest.origins):
        if (
            beat <= previous_beat or origin.beat != beat
            or origin.session_id != manifest.session_id or origin.proof_id != manifest.proof_id
        ):
            raise StudioError(500, 'archive_alignment_failure')
        previous_beat = beat


def build_closeout_manifest(session_id, proof_id, entries: tuple[ProgramEntry, ...]):
    manifest = CloseoutManifest(
        session_id, proof_id,
        tuple(entry.beat for entry in entries),
        tuple(entry.program for entry in entries),
        tuple(entry.origin for entry in entries),
    )
    validate_manifest_alignment(manifest)
    return manifest
