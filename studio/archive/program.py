from dataclasses import dataclass

from studio.record.provenance import TakeOrigin
from studio.record.takes import list_recorded_takes


@dataclass(frozen=True)
class ProgramEntry:
    beat: int
    program: int
    origin: TakeOrigin


def collect_actual_program(db, session_id):
    return tuple(
        ProgramEntry(take.origin.beat, take.program, take.origin)
        for take in list_recorded_takes(db, session_id)
    )
