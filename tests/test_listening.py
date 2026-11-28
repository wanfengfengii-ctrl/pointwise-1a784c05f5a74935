from tests.support import StudioTestCase, report_scenario


class ListeningTests(StudioTestCase):
    def swapped_takes(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        first = studio.take(session, 1, 8, 8)
        studio.route(session)
        second = studio.take(session, 2, 8, 5)
        return session, first, second

    def test_v5_equal_program(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        inputs = [(8, 8), (8, 5), (5, 8)]
        takes = [studio.take(session, beat, left, right) for beat, (left, right) in enumerate(inputs, 1)]
        for beat in range(1, 4):
            self.assertEqual(len(studio.relay(session, beat)), 4)
        a = studio.listen(session, '甲', 1, 3)
        b = studio.listen(session, '乙', 1, 3)
        actual = [take['program'] for take in takes]
        downstream = {'甲': a['samples'], '乙': b['samples']}
        expected = {'甲': [8, 5, 8], '乙': [8, 8, 5]}
        self.assertEqual(actual, [10, 10, 10])
        self.assertEqual(downstream, expected)
        self.assertNotEqual(a['receipt_id'], b['receipt_id'])
        self.assertEqual(a['origins'], [take['origin'] for take in takes])
        self.assertEqual(b['origins'], a['origins'])
        report_scenario(
            'v5.equal_program', inputs, [10, 10, 10], actual, expected, downstream,
            ['studio/record/mix.py', 'studio/record/handoff.py', 'studio/listen/eligibility.py'],
            '手算 16、13、13 均限幅为 10，甲保留右路，乙保留左路。',
        )

    def test_v6_seat_ready(self):
        studio = self.studio
        session, first, second = self.swapped_takes()
        first_parts, second_parts = studio.parts(first), studio.parts(second)
        for name in ('binding', 'program', 'right'):
            studio.send(first_parts[name])
        for part in second_parts.values():
            studio.send(part)
        studio.stop('recording')
        studio.restart('listening')
        a = studio.listen(session, '甲', 1, 2)
        waiting = studio.listen(session, '乙', 1, 2, 202)
        self.assertEqual(waiting['first_missing'], 1)
        self.assertNotIn('receipt_id', waiting)
        self.assertEqual(a['samples'], [8, 8])
        self.assertEqual(studio.rows('listening', 'SELECT seat FROM pending_windows'), [('乙',)])
        self.assertEqual(studio.rows('listening', 'SELECT seat FROM listen_receipts'), [('甲',)])
        studio.send(second_parts['left'])
        self.assertEqual(studio.listen(session, '乙', 1, 2, 202), waiting)
        delivery = studio.send(first_parts['left'])
        self.assertEqual(studio.send(first_parts['left']), delivery)
        b = studio.listen(session, '乙', 1, 2)
        self.assertEqual(b['samples'], [8, 5])
        self.assertEqual(a['origins'], [first['origin'], second['origin']])
        self.assertEqual(b['origins'], a['origins'])
        self.assertEqual(studio.rows('listening', 'SELECT COUNT(*) FROM pending_windows'), [(0,)])
        studio.restart('listening')
        self.assertEqual(studio.read_receipt(a['receipt_id']), a)
        self.assertEqual(studio.read_receipt(b['receipt_id']), b)
        self.assertEqual(studio.listen(session, '乙', 1, 2), b)

    def test_v6_same_value(self):
        studio = self.studio
        session, first, second = self.swapped_takes()
        old_parts, new_parts = studio.parts(first), studio.parts(second)
        studio.send(old_parts['binding'])
        first_new = studio.send(new_parts['left'])
        studio.send(new_parts['right'])
        studio.send(new_parts['binding'])
        self.assertEqual(new_parts['left']['sample'], old_parts['left']['sample'])
        self.assertEqual(studio.listen(session, '乙', 1, 2, 202)['first_missing'], 1)
        self.assertEqual(studio.send(new_parts['left']), first_new)
        self.assertEqual(studio.listen(session, '乙', 1, 2, 202)['first_missing'], 1)
        late = studio.send(old_parts['left'])
        self.assertNotEqual(late['delivery_id'], first_new['delivery_id'])
        self.assertEqual(studio.send(old_parts['left']), late)
        self.assertEqual(studio.rows('listening', "SELECT COUNT(*) FROM delivery_parts WHERE part = 'left'"), [(2,)])
        signed = studio.listen(session, '乙', 1, 2)
        self.assertEqual(signed['samples'], [8, 5])
        self.assertEqual(signed['origins'], [first['origin'], second['origin']])

    def test_v6_conflict(self):
        studio = self.studio
        session, first, second = self.swapped_takes()
        parts = studio.parts(first)
        studio.send(parts['binding'])
        original = studio.send(parts['right'])
        self.assertEqual(studio.send({**parts['right'], 'sample': 1}, 409), {'error': 'delivery_content_conflict'})
        wrong = {**parts['right'], 'take_id': second['origin']['take_id']}
        self.assertEqual(studio.send(wrong, 409), {'error': 'take_origin_conflict'})
        self.assertEqual(studio.send({**parts['binding'], 'binding': {'left': '乙', 'right': '甲'}}, 409),
                         {'error': 'delivery_content_conflict'})
        self.assertEqual(studio.send(parts['right']), original)
        receipt = studio.listen(session, '甲', 1, 1)
        self.assertEqual(receipt['samples'], [8])
        self.assertEqual(receipt['origins'], [first['origin']])

    def test_v6_invalid_window(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        self.assertEqual(studio.listen(session, '甲', 2, 1, 400), {'error': 'invalid_window'})
        self.assertEqual(studio.listen(session, '丙', 1, 1, 400), {'error': 'invalid_seat'})
        self.assertEqual(studio.listen(session, '甲', True, 1, 400), {'error': 'invalid_first'})
        self.assertEqual(studio.rows('listening', 'SELECT COUNT(*) FROM pending_windows'), [(0,)])
        self.assertEqual(studio.rows('listening', 'SELECT COUNT(*) FROM listen_receipts'), [(0,)])

    def test_v6_provisional_channel_needs_matching_head(self):
        studio = self.studio
        session, first, second = self.swapped_takes()
        first_parts = studio.parts(first)
        displaced = {**first_parts['right'], 'take_id': second['origin']['take_id']}
        studio.send(displaced)
        accepted = studio.send(first_parts['right'])
        studio.restart('listening')
        self.assertEqual(studio.send(first_parts['right']), accepted)
        self.assertEqual(studio.listen(session, '甲', 1, 1, 202)['first_missing'], 1)
        studio.send(first_parts['binding'])
        signed = studio.listen(session, '甲', 1, 1)
        self.assertEqual(signed['samples'], [8])
        self.assertEqual(signed['origins'], [first['origin']])
        self.assertEqual(studio.listen(session, '乙', 1, 1, 202)['first_missing'], 1)

    def test_v6_confirmed_zero_is_ready(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        studio.route(session, {'left': '甲', 'right': '甲'})
        take = studio.take(session, 1, 14, -8)
        parts = studio.parts(take)
        studio.send(parts['binding'])
        a = studio.listen(session, '甲', 1, 1)
        self.assertEqual(a['samples'], [0])
        self.assertEqual(a['origins'], [take['origin']])
        studio.send(parts['right'])
        self.assertEqual(studio.listen(session, '乙', 1, 1, 202)['first_missing'], 1)
        studio.send(parts['left'])
        self.assertEqual(studio.listen(session, '乙', 1, 1)['samples'], [6])
