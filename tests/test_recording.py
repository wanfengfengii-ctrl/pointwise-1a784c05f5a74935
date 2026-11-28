from tests.support import INITIAL_BINDING, SWAPPED_BINDING, StudioTestCase


class RecordingTests(StudioTestCase):
    def test_v3_effective_beat(self):
        studio = self.studio
        opened = studio.open_show()
        session = opened['session_id']
        first = studio.take(session, 1, 8, 8)
        change = studio.route(session)
        self.assertEqual(change['effective_beat'], 2)
        second = studio.take(session, 2, 8, 5)
        self.assertEqual(first['origin']['binding'], INITIAL_BINDING)
        self.assertEqual(second['origin']['binding'], SWAPPED_BINDING)
        self.assertEqual([first['program'], second['program']], [10, 10])
        self.assertNotEqual(first['origin']['take_id'], second['origin']['take_id'])
        self.assertEqual(first['origin']['proof_id'], opened['proof_id'])
        self.assertEqual(studio.parts(first)['binding']['binding'], INITIAL_BINDING)
        self.assertEqual(studio.parts(second)['binding']['binding'], SWAPPED_BINDING)

    def test_v3_invalid_route(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        studio.take(session, 1, 8, 8)
        self.assertEqual(studio.route(session, {'left': '乙'}, 400), {'error': 'invalid_binding'})
        self.assertEqual(studio.route(session, {'left': '乙', 'right': '丙'}, 400), {'error': 'invalid_binding'})
        self.assertEqual(studio.take(session, 2, 8, 5)['origin']['binding'], INITIAL_BINDING)
        self.assertEqual(studio.rows('recording', 'SELECT effective_beat FROM routes'), [('1',)])

    def test_v3_signed_mix(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        first = studio.take(session, 1, 14, -8)
        studio.route(session)
        second = studio.take(session, 2, -8, -8)
        self.assertEqual([first['program'], second['program']], [6, -10])
        self.assertEqual(first['samples'], {'left': 14, 'right': -8})
        self.assertEqual(second['samples'], {'left': -8, 'right': -8})
        self.assertEqual(first['origin']['binding'], INITIAL_BINDING)
        self.assertEqual(second['origin']['binding'], SWAPPED_BINDING)
        self.assertEqual(studio.archive(session)['program'], [6, -10])

    def test_v3_unrecorded_route_boundary_can_be_replaced(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        first = studio.take(session, 2, 1, 2)
        self.assertEqual(studio.route(session)['effective_beat'], 3)
        self.assertEqual(studio.route(session, {'left': '甲', 'right': '甲'})['effective_beat'], 3)
        later = studio.take(session, 10, 1, 2)
        earlier = studio.take(session, 1, 1, 2)
        self.assertEqual(later['origin']['binding'], {'left': '甲', 'right': '甲'})
        self.assertEqual(earlier['origin']['binding'], INITIAL_BINDING)
        self.assertEqual(studio.take(session, 2, 1, 2), first)
        self.assertEqual(studio.route(session)['effective_beat'], 11)

    def test_v4_replay(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        first = studio.take(session, 1, 8, 8)
        studio.route(session)
        self.assertEqual(studio.take(session, 1, 8, 8), first)
        self.assertEqual(studio.take(session, 1, 1, 1, 409), {'error': 'take_input_conflict'})
        self.assertEqual(studio.take(session, 1, 8, 8), first)
        archive = studio.archive(session)
        self.assertEqual(archive['program'], [10])
        self.assertEqual(archive['origins'], [first['origin']])
