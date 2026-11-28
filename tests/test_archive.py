from contextlib import closing
import sqlite3

from tests.support import StudioTestCase, report_scenario


class ArchiveTests(StudioTestCase):
    def test_v7_numeric_order(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        late = studio.take(session, 10, -8, -8)
        early = studio.take(session, 2, 4, 2)
        studio.relay(session, 2)
        receipt = studio.listen(session, '甲', 2, 2)
        saved = studio.archive(session)
        studio.restart('recording')
        studio.restart('listening')
        archive = studio.read_archive(saved['archive_id'])
        self.assertEqual(archive, saved)
        self.assertEqual(archive['beats'], [2, 10])
        self.assertEqual(archive['program'], [6, -10])
        self.assertEqual(archive['origins'], [early['origin'], late['origin']])
        replayed = studio.read_receipt(receipt['receipt_id'])
        self.assertEqual(replayed, receipt)
        self.assertEqual(replayed['samples'], [2])
        self.assertEqual(replayed['origins'], [early['origin']])
        report_scenario(
            'v7.numeric_order', [{'beat': 10, 'samples': [-8, -8]}, {'beat': 2, 'samples': [4, 2]}],
            [2, 10], archive['beats'], {'program': [6, -10], '甲第2拍': [2]},
            {'program': archive['program'], '甲第2拍': replayed['samples']},
            ['studio/record/takes.py', 'studio/archive/manifest.py', 'studio/archive/retrieval.py'],
            '按整数排列实录拍号，手算两拍和与限幅，甲只听第 2 拍右路。',
        )

    def test_v7_repeat_init(self):
        studio = self.studio
        opened = studio.open_show(label='用户录入的校样')
        session = opened['session_id']
        take = studio.take(session, 1, 7, -3)
        sent = studio.relay(session, 1)
        receipt = studio.listen(session, '甲', 1, 1)
        archive = studio.archive(session)
        for role in ('recording', 'listening'):
            studio.restart(role)
            studio.restart(role)
        proof = studio.record('/proofs/' + opened['proof_id'])
        self.assertEqual(proof['label'], '用户录入的校样')
        self.assertEqual(studio.record('/sessions/' + session), {**opened, 'sealed': True})
        self.assertEqual(studio.parts(take)['left']['sample'], 7)
        self.assertEqual(studio.relay(session, 1), sent)
        self.assertEqual(studio.read_archive(archive['archive_id']), archive)
        self.assertEqual(studio.read_receipt(receipt['receipt_id']), receipt)
        self.assertEqual(archive['origins'], [take['origin']])
        self.assertEqual(receipt['samples'], [-3])

    def test_v7_unknown_id(self):
        studio = self.studio
        self.assertEqual(studio.read_archive('archive_unknown', 404), {'error': 'archive_not_found'})
        self.assertEqual(studio.read_receipt('receipt_unknown', 404), {'error': 'receipt_not_found'})

    def test_v8_atomic_close(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        first = studio.take(session, 1, 8, 8)
        with closing(sqlite3.connect(studio.paths['recording'])) as db, db:
            db.execute('''CREATE TRIGGER reject_archive BEFORE INSERT ON closeouts
                          BEGIN SELECT RAISE(ABORT, 'test archive write failure'); END''')
        failure = studio.archive(session, 500)
        self.assertEqual(failure, {'error': 'storage_failure'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM closeouts'), [(0,)])
        self.assertFalse(studio.record('/sessions/' + session)['sealed'])
        second = studio.take(session, 2, 1, 2)
        with closing(sqlite3.connect(studio.paths['recording'])) as db, db:
            db.execute('DROP TRIGGER reject_archive')
        archived = studio.archive(session)
        self.assertEqual(archived['program'], [10, 3])
        self.assertEqual(archived['origins'], [first['origin'], second['origin']])
        self.assertTrue(studio.record('/sessions/' + session)['sealed'])

    def test_v8_reopen_guard(self):
        studio = self.studio
        session = studio.open_show()['session_id']
        take = studio.take(session, 1, 8, 8)
        archived = studio.archive(session)
        studio.restart('recording')
        self.assertEqual(studio.take(session, 2, 8, 5, 409), {'error': 'session_sealed'})
        self.assertEqual(studio.take(session, 1, 8, 8, 409), {'error': 'session_sealed'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM takes'), [(1,)])
        self.assertEqual(studio.archive(session), archived)
        self.assertEqual(studio.read_archive(archived['archive_id']), archived)
        self.assertEqual(archived['program'], [10])
        self.assertEqual(archived['origins'], [take['origin']])
