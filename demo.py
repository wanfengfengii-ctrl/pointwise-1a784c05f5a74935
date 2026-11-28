import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import LocalStudio, report_scenario


SAMPLE = Path(__file__).resolve().parent / 'samples' / 'evening.json'


def verify(actual, expected):
    if actual != expected:
        raise AssertionError(f'expected {expected!r}, received {actual!r}')


def run(studio, scenario):
    draft = studio.record('/proofs/drafts', scenario['proof'])
    verify(draft['preview'], 10)
    proof = studio.record('/proofs/freeze', {'draft_id': draft['draft_id']})
    opened = studio.record('/sessions', {'proof_id': proof['proof_id'], 'binding': scenario['initial_binding']})
    session = opened['session_id']
    verify(opened['proof_id'], proof['proof_id'])
    first_input, second_input = scenario['takes']
    first = studio.record('/takes', {'session_id': session, **first_input})
    change = studio.route(session, scenario['next_binding'])
    verify(change['effective_beat'], second_input['beat'])
    second = studio.record('/takes', {'session_id': session, **second_input})
    origins = [first['origin'], second['origin']]
    verify([origin['binding'] for origin in origins], [scenario['initial_binding'], scenario['next_binding']])
    verify([first['program'], second['program']], [10, 10])

    held_channel = scenario['held_part']
    first_parts, second_parts = studio.parts(first), studio.parts(second)
    studio.send(first_parts['right'])
    studio.send(first_parts['binding'])
    studio.send(first_parts['program'])
    sent = {part['part']: part for part in studio.relay(session, second_input['beat'])}
    studio.stop('recording')
    a = studio.listen(session, '甲', 1, 2)
    wait = studio.listen(session, '乙', 1, 2, 202)
    verify(a['samples'], [8, 8])
    verify(wait['first_missing'], 1)
    verify('receipt_id' in wait, False)
    studio.restart('listening')
    verify(studio.send(second_parts[held_channel]), sent[held_channel])
    verify(studio.listen(session, '乙', 1, 2, 202), wait)
    accepted = studio.send(first_parts[held_channel])
    verify(studio.send(first_parts[held_channel]), accepted)
    b = studio.listen(session, '乙', 1, 2)
    verify(b['samples'], [8, 5])
    verify(a['origins'], origins)
    verify(b['origins'], origins)

    studio.start('recording')
    archived = studio.archive(session)
    verify(archived['program'], [10, 10])
    verify(archived['beats'], [1, 2])
    verify(archived['origins'], origins)
    studio.restart('recording')
    studio.restart('listening')
    original_archive = studio.read_archive(archived['archive_id'])
    original_a = studio.read_receipt(a['receipt_id'])
    original_b = studio.read_receipt(b['receipt_id'])
    verify(original_archive, archived)
    verify(original_a, a)
    verify(original_b, b)
    verify(studio.take(session, 3, 1, 1, 409), {'error': 'session_sealed'})
    report_scenario(
        'v6.seat_ready',
        {'title': scenario['title'], 'takes': scenario['takes'], 'held': {'beat': 1, 'channel': held_channel}},
        {'甲先签': [8, 8], '乙缺拍': 1}, {'甲先签': a['samples'], '乙缺拍': wait['first_missing']},
        {'甲': [8, 8], '乙': [8, 5], 'program': [10, 10]},
        {'甲': original_a['samples'], '乙': original_b['samples'], 'program': original_archive['program']},
        ['studio/record/handoff.py', 'studio/listen/delivery.py', 'studio/listen/eligibility.py',
         'studio/listen/receipts.py', 'studio/archive/closeout.py'],
        '按当拍绑定手算甲保留首拍右路和次拍左路，乙保留首拍左路和次拍右路。两拍的原始总值限幅为 10。',
    )
    print(json.dumps({'archive': original_archive, 'receipts': [original_a, original_b]}, ensure_ascii=False))


def main():
    scenario = json.loads(SAMPLE.read_text(encoding='utf-8'))
    with TemporaryDirectory(prefix='yuqiao-demo-') as path, LocalStudio(path) as studio:
        run(studio, scenario)


if __name__ == '__main__':
    main()
