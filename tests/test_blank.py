from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import unittest
from urllib.error import URLError

from tests.blank_fixture import linked_studio


class BlankTestCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='yuqiao-blank-'))
        self.directory = directory
        self.studio = self.enterContext(linked_studio(directory))

    def restore_listening(self):
        self.studio.relays['listening'].set_target(self.studio.port('listening'))

    def open_show(self):
        return self.studio.open_show()['session_id']


class BlankFirstTests(BlankTestCase):
    def _suspend_take(self, session, samples):
        """Submit a take that the listening authority sees but never decides."""
        relay = self.studio.relays['listening']
        with ThreadPoolExecutor(max_workers=1) as pool, \
                relay.fault('hold', 'POST', '/blank-beats/reserve-take') as held:
            future = pool.submit(self.studio.record, '/takes', {
                'session_id': session, 'beat': 1, 'samples': samples,
            })
            self.assertTrue(held.arrived.wait(timeout=5), 'take did not reach the authority')
            self.studio.stop('recording')
            relay.set_target(None)
            held.release.set()
            with self.assertRaises((URLError, OSError)):
                future.result(timeout=5)

    def test_blank_first_only(self):
        studio = self.studio
        session = self.open_show()
        self.assertEqual(studio.blank_prepare(session, 1, 'gap-1'),
                         {'status': 'ready', 'session_id': session, 'beat': 1, 'proposal_id': 'gap-1'})
        self.assertEqual(studio.blank_prepare(session, 1, 'gap-1')['status'], 'ready')

        self._suspend_take(session, {'left': 8, 'right': 5})

        blank = studio.blank_confirm('gap-1', 'leave-1')
        self.assertEqual(blank['status'], 'blank')
        origin = blank['origin']
        self.assertEqual((origin['kind'], origin['session_id'], origin['beat'], origin['proposal_id']),
                         ('blank', session, 1, 'gap-1'))
        self.assertTrue(origin['blank_receipt_id'])
        self.assertEqual(studio.blank_confirm('gap-1', 'leave-1'), blank)

        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [0])
        self.assertEqual(a['origins'], [origin])

        # Recording reopens but still cannot verify the blank: closeout waits.
        studio.restart('recording')
        self.assertEqual(studio.archive(session, status=202), {'status': 'pending'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM closeouts'), [(0,)])

        # Restore the handoff; the stranded take for the blank beat is refused.
        self.restore_listening()
        self.assertEqual(studio.take(session, 1, 8, 5, 409), {'error': 'blank_beat'})

        archived = studio.archive(session)
        self.assertEqual(archived['beats'], [1])
        self.assertEqual(archived['program'], [0])
        self.assertEqual(archived['origins'], [origin])
        self.assertEqual(archived['origins'], a['origins'])

        studio.restart('recording')
        studio.restart('listening')
        self.assertEqual(studio.read_archive(archived['archive_id']), archived)
        self.assertEqual(studio.read_receipt(a['receipt_id']), a)
        self.assertEqual(studio.blank_proposal('gap-1'), blank)
        # A formally blank beat has no take delivery to extract.
        self.assertEqual(
            studio.record(f'/sessions/{session}/takes/1/delivery', status=404),
            {'error': 'take_not_found'},
        )

    def test_blank_first_with_second_beat(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-1')
        blank = studio.blank_confirm('gap-1', 'leave-1')
        second = studio.take(session, 2, 2, 1)
        archived = studio.archive(session)
        self.assertEqual(archived['beats'], [1, 2])
        self.assertEqual(archived['program'], [0, 3])
        self.assertEqual(archived['origins'], [blank['origin'], second['origin']])
        # Listening window covering the blank beat also records a zero.
        a = studio.listen(session, '甲', 1, 2, 202)
        self.assertEqual(a['first_missing'], 2)  # beat 2 evidence not yet delivered
        studio.relay(session, 2)
        studio.restart('listening')
        signed = studio.listen(session, '甲', 1, 2)
        self.assertEqual(signed['samples'], [0, 1])
        self.assertEqual(signed['origins'], [blank['origin'], second['origin']])


class TakeFirstTests(BlankTestCase):
    def test_take_first(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-1')
        take = studio.take(session, 1, 8, 5)
        # The success reply was lost; an identical replay yields the same take.
        self.assertEqual(studio.take(session, 1, 8, 5), take)
        self.assertEqual(studio.blank_confirm('gap-1', 'leave-1', 409), {'error': 'take_won'})
        self.assertEqual(studio.listen(session, '甲', 1, 1, 202)['first_missing'], 1)

        studio.relay(session, 1)
        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [5])
        self.assertEqual(a['origins'], [take['origin']])
        archived = studio.archive(session)
        self.assertEqual(archived['program'], [10])
        self.assertEqual(archived['beats'], [1])
        self.assertEqual(archived['origins'], [take['origin']])
        self.assertEqual(a['origins'], archived['origins'])

    def test_take_first_zero_keeps_take_origin(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-z')
        take = studio.take(session, 1, 0, 0)
        studio.relay(session, 1)
        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [0])
        self.assertEqual(a['origins'], [take['origin']])
        archived = studio.archive(session)
        self.assertEqual(archived['program'], [0])
        self.assertEqual(archived['origins'], [take['origin']])
        self.assertNotIn('blank_receipt_id', archived['origins'][0])

    def test_take_first_archives_before_relay(self):
        # A stored take is enough to archive, exactly as in the original rules;
        # deliveries are only needed by the listening seat.
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-r')
        take = studio.take(session, 1, 8, 5)
        archived = studio.archive(session)
        self.assertEqual(archived['beats'], [1])
        self.assertEqual(archived['program'], [10])
        self.assertEqual(archived['origins'], [take['origin']])


class LostAnswerTests(BlankTestCase):
    def test_other_beats_still_record_when_authority_unreachable(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-7')
        studio.relays['listening'].set_target(None)
        self.assertEqual(studio.take(session, 1, 8, 5, 202), {'status': 'pending'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM takes'), [(0,)])
        other = studio.take(session, 2, 2, 1)
        self.assertEqual(other['program'], 3)
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM takes'), [(1,)])
    def test_lost_answer_resumes_same_proposal(self):
        studio = self.studio
        session = self.open_show()
        relay = studio.relays['listening']
        with relay.fault('drop', 'POST', '/blank-beats/prepare') as dropped:
            self.assertEqual(studio.blank_prepare(session, 1, 'gap-1', status=202), {'status': 'pending'})
            self.assertTrue(dropped.forwarded.is_set(), 'prepare was not processed before the lost reply')

        # Reopen and continue the same proposal; no second application appears.
        studio.restart('recording')
        ready = studio.blank_prepare(session, 1, 'gap-1')
        self.assertEqual(ready['status'], 'ready')
        self.assertEqual(studio.rows('listening', 'SELECT COUNT(*) FROM blank_proposals'), [(1,)])
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM blank_proposals'), [(1,)])

        # Exclusive eligibility alone cannot sign a final product.
        self.assertEqual(studio.listen(session, '甲', 1, 1, 202)['first_missing'], 1)
        self.assertEqual(studio.archive(session, status=202), {'status': 'pending'})

        # Same proposal id with a different beat is rejected.
        self.assertEqual(studio.blank_prepare(session, 2, 'gap-1', status=409), {'error': 'proposal_conflict'})

        # Continue the same take and follow the original chain.
        take = studio.take(session, 1, 8, 5)
        studio.relay(session, 1)
        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [5])
        archived = studio.archive(session)
        self.assertEqual(archived['program'], [10])
        self.assertEqual(archived['origins'], [take['origin']])
        studio.restart('listening')
        self.assertEqual(studio.read_receipt(a['receipt_id']), a)
        self.assertEqual(studio.blank_proposal('gap-1')['status'], 'taken')

    def test_interrupted_take_not_final_until_resumed(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-1')
        relay = studio.relays['listening']
        # The authority reserves the take, but the recorder loses the reply and
        # so never stores it. Neither seat nor clerk may sign off on eligibility.
        with relay.fault('drop', 'POST', '/blank-beats/reserve-take') as dropped:
            self.assertEqual(studio.take(session, 1, 8, 5, 202), {'status': 'pending'})
            self.assertTrue(dropped.forwarded.is_set(), 'reservation was not committed before the lost reply')
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM takes'), [(0,)])
        self.assertEqual(studio.listen(session, '甲', 1, 1, 202)['first_missing'], 1)
        self.assertEqual(studio.archive(session, status=202), {'status': 'pending'})
        self.assertEqual(studio.blank_confirm('gap-1', 'leave-1', 409), {'error': 'take_won'})

        # Resume the same take; it adopts the reserved take identity and closes.
        take = studio.take(session, 1, 8, 5)
        self.assertEqual(take['origin']['take_id'], studio.blank_proposal('gap-1')['take_id'])
        self.assertEqual(studio.take(session, 1, 8, 5), take)
        self.assertEqual(studio.take(session, 1, 9, 5, 409), {'error': 'take_input_conflict'})
        studio.relay(session, 1)
        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [5])
        archived = studio.archive(session)
        self.assertEqual(archived['program'], [10])
        self.assertEqual(archived['origins'], [take['origin']])


class ConflictTests(BlankTestCase):
    def test_proposal_and_request_conflicts(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-1')
        self.assertEqual(studio.blank_prepare(session, 1, 'gap-2', status=409), {'error': 'proposal_conflict'})
        self.assertEqual(studio.blank_prepare(session, 2, 'gap-1', status=409), {'error': 'proposal_conflict'})
        blank = studio.blank_confirm('gap-1', 'leave-1')
        self.assertEqual(studio.blank_confirm('gap-1', 'leave-1'), blank)
        self.assertEqual(studio.blank_confirm('gap-1', 'leave-2', status=409), {'error': 'blank_already_signed'})
        self.assertEqual(studio.blank_confirm('gap-2', 'leave-1', status=409), {'error': 'request_conflict'})

    def test_confirmed_take_rejects_blank(self):
        studio = self.studio
        session = self.open_show()
        studio.blank_prepare(session, 1, 'gap-9')
        studio.take(session, 1, 3, 4)
        self.assertEqual(studio.blank_confirm('gap-9', 'leave-9', 409), {'error': 'take_won'})
        self.assertEqual(studio.blank_proposal('gap-9')['status'], 'taken')
        self.assertEqual(studio.blank_session(session)['status'], 'final')


if __name__ == '__main__':
    unittest.main()
