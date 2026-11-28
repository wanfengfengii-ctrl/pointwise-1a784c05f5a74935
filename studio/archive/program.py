from dataclasses import dataclass

from studio.record.takes import list_recorded_takes


@dataclass(frozen=True)
class ProgramEntry:
    beat: int
    program: int
    origin: dict


def collect_actual_program(db, session_id, blank_origins=()):
    """Merge recorded takes with formally signed blank beats, ordered by beat.

    ``blank_origins`` are the full origin objects handed back by the listening
    authority; they are embedded unchanged so every deliverable cites the same
    blank first-receipt.
    """
    entries = [
        ProgramEntry(take.origin.beat, take.program, take.origin.as_dict())
        for take in list_recorded_takes(db, session_id)
    ]
    for origin in blank_origins:
        entries.append(ProgramEntry(origin['beat'], 0, dict(origin)))
    entries.sort(key=lambda entry: entry.beat)
    return tuple(entries)
