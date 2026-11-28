"""Deterministic demonstration of designated blank beats via the linked fixture."""
from concurrent.futures import ThreadPoolExecutor
import json
from tempfile import TemporaryDirectory
from urllib.error import URLError

from tests.blank_fixture import linked_studio
from tests.support import report_scenario


def _detail(session, seat, first, last):
    return {'session_id': session, 'seat': seat, 'first': first, 'last': last}


def run_blank_first(studio):
    session = studio.open_show()['session_id']
    ready = studio.blank_prepare(session, 1, 'gap-1')
    # A take for the designated beat is in flight but the authority withholds
    # the decision; the recorder is taken offline while the blank is signed.
    relay = studio.relays['listening']
    with ThreadPoolExecutor(max_workers=1) as pool, \
            relay.fault('hold', 'POST', '/blank-beats/reserve-take') as held:
        stranded = pool.submit(studio.take, session, 1, 8, 5)
        assert held.arrived.wait(timeout=5)
        studio.stop('recording')
        relay.set_target(None)
        held.release.set()
        try:
            stranded.result(timeout=5)
        except (URLError, OSError):
            pass
    blank = studio.blank_confirm('gap-1', 'leave-1')
    origin = blank['origin']
    a = studio.listen(session, '甲', 1, 1)
    # Recording reopens but still cannot verify the blank: it stays open even so.
    studio.restart('recording')
    pending = studio.archive(session, status=202)
    # Restoring the terminal handoff lets the stranded take arrive and be refused.
    relay.set_target(studio.port('listening'))
    refused = studio.take(session, 1, 8, 5, 409)
    archived = studio.archive(session)
    assert pending == {'status': 'pending'} and refused == {'error': 'blank_beat'}
    assert a['samples'] == [0] and a['origins'] == [origin]
    assert archived['beats'] == [1] and archived['program'] == [0]
    assert archived['origins'] == [origin] == a['origins']
    report_scenario(
        'v9.blank_first',
        {'session': session, 'proposal': ready['proposal_id']},
        {'甲返听': [0], '节目': [0], '封录待核': 'pending'},
        {'甲返听': a['samples'], '节目': archived['program'], '封录待核': pending['status']},
        {'甲返听出处': origin, '归档出处': archived['origins'][0]},
        {'甲返听出处': a['origins'][0], '归档出处': archived['origins'][0]},
        ['studio/blank/listening.py', 'studio/blank/recording.py',
         'studio/listen/eligibility.py', 'studio/archive/closeout.py'],
        '留白在先由接收台离线签出，返听与归档都记 0 并引用同一条留白首执，滞留补录被拒。',
    )
    return {'case': 'blank_first', 'listen': a['samples'], 'program': archived['program'],
            'origin': origin}


def run_take_first(studio):
    session = studio.open_show()['session_id']
    studio.blank_prepare(session, 1, 'gap-2')
    take = studio.take(session, 1, 8, 5)
    refusal = studio.blank_confirm('gap-2', 'leave-2', 409)
    assert refusal == {'error': 'take_won'}
    studio.relay(session, 1)
    a = studio.listen(session, '甲', 1, 1)
    archived = studio.archive(session)
    assert a['samples'] == [5] and a['origins'] == [take['origin']]
    assert archived['program'] == [10] and archived['origins'] == [take['origin']]
    report_scenario(
        'v9.take_first',
        {'session': session, 'take': take['origin']['take_id']},
        {'甲返听': [5], '节目': [10], '留白确认': 'take_won'},
        {'甲返听': a['samples'], '节目': archived['program'], '留白确认': refusal['error']},
        {'甲返听出处': take['origin'], '归档出处': archived['origins'][0]},
        {'甲返听出处': a['origins'][0], '归档出处': archived['origins'][0]},
        ['studio/blank/listening.py', 'studio/record/intake.py',
         'studio/listen/eligibility.py', 'studio/archive/closeout.py'],
        '实录在先时接收台拒绝留白，返听与归档都引用同一条实录出处。',
    )
    return {'case': 'take_first', 'listen': a['samples'], 'program': archived['program'],
            'origin': take['origin']}


def run_lost_answer(studio):
    session = studio.open_show()['session_id']
    relay = studio.relays['listening']
    with relay.fault('drop', 'POST', '/blank-beats/prepare') as dropped:
        pending = studio.blank_prepare(session, 1, 'gap-3', status=202)
        assert dropped.forwarded.is_set()
    studio.restart('recording')
    resumed = studio.blank_prepare(session, 1, 'gap-3')
    blank = studio.blank_confirm('gap-3', 'leave-3')
    a = studio.listen(session, '甲', 1, 1)
    archived = studio.archive(session)
    assert pending == {'status': 'pending'} and resumed['status'] == 'ready'
    assert blank['origin'] == archived['origins'][0]
    report_scenario(
        'v9.lost_answer',
        {'session': session, 'proposal': 'gap-3'},
        {'首答': 'pending', '续办': 'ready'},
        {'首答': pending['status'], '续办': resumed['status']},
        {'甲返听': [0], '节目': [0]},
        {'甲返听': a['samples'], '节目': archived['program']},
        ['studio/blank/peer.py', 'studio/blank/recording.py', 'studio/blank/listening.py'],
        '准备答复丢失后按原号同参续办，不形成第二笔申请，最终成品引用同一留白首执。',
    )
    return {'case': 'lost_answer', 'listen': a['samples'], 'program': archived['program'],
            'origin': blank['origin']}


def main():
    with TemporaryDirectory(prefix='yuqiao-blank-demo-') as path, linked_studio(path) as studio:
        results = [run_blank_first(studio), run_take_first(studio), run_lost_answer(studio)]
    print(json.dumps({'blank_demo': results}, ensure_ascii=False))


if __name__ == '__main__':
    main()
