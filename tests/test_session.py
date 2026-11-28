from tests.support import INITIAL_BINDING, StudioTestCase


class SessionTests(StudioTestCase):
    def test_v1_frozen_snapshot(self):
        studio = self.studio
        label = '开场试声'
        first = studio.record('/proofs', {'label': label, 'samples': {'left': 8, 'right': 8}})
        second = studio.record('/proofs', {'label': label, 'samples': {'left': -8, 'right': -8}})
        self.assertEqual(first['preview'], 10)
        self.assertEqual(second['preview'], -10)
        self.assertNotEqual(first['proof_id'], second['proof_id'])
        opened = studio.record('/sessions', {'proof_id': first['proof_id'], 'binding': INITIAL_BINDING})
        self.assertEqual(opened['proof_id'], first['proof_id'])
        self.assertEqual(opened['initial_binding'], INITIAL_BINDING)
        self.assertFalse(opened['sealed'])
        old = studio.record('/proofs/' + first['proof_id'])
        self.assertEqual(old, first)
        self.assertEqual(old['samples'], {'left': 8, 'right': 8})
        self.assertEqual(studio.record('/sessions/' + opened['session_id']), opened)

    def test_v1_signed_bounds(self):
        studio = self.studio
        for left, right, expected in [(14, -8, 6), (-8, -8, -10), (10**80, -(10**80) + 3, 3)]:
            with self.subTest(left=left, right=right):
                samples = {'left': left, 'right': right}
                proof = studio.record('/proofs', {'label': '电平检查', 'samples': samples})
                self.assertEqual(proof['preview'], expected)
                self.assertEqual(studio.record('/proofs/' + proof['proof_id'])['samples'], samples)
        invalid = [{'left': 8}, {'left': None, 'right': 8}, {'left': True, 'right': 8},
                   {'left': 8.0, 'right': 8}, {'left': '8', 'right': 8}]
        for samples in invalid:
            with self.subTest(samples=samples):
                result = studio.record('/proofs', {'label': '无效', 'samples': samples}, status=400)
                self.assertEqual(result, {'error': 'invalid_samples'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM draft_samples'), [(3,)])
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM proof_revisions'), [(3,)])

    def test_v2_freeze_gate(self):
        studio = self.studio
        draft = studio.record('/proofs/drafts', {'label': '待校样', 'samples': {'left': 8, 'right': 8}})
        self.assertEqual(draft['preview'], 10)
        result = studio.record('/sessions', {'proof_id': draft['draft_id'], 'binding': INITIAL_BINDING}, 409)
        self.assertEqual(result, {'error': 'proof_not_frozen'})
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM sessions'), [(0,)])
        binding = {'left': '甲', 'right': '甲'}
        proof = studio.record('/proofs/freeze', {'draft_id': draft['draft_id']})
        self.assertEqual(proof['preview'], 10)
        self.assertEqual(proof, studio.record('/proofs/freeze', {'draft_id': draft['draft_id']}))
        rejected = studio.record('/sessions', {'proof_id': proof['proof_id'], 'binding': binding}, 400)
        self.assertEqual(rejected, {'error': 'incomplete_initial_cast'})
        opened = studio.record('/sessions', {'proof_id': proof['proof_id'], 'binding': INITIAL_BINDING})
        self.assertEqual(opened['proof_id'], proof['proof_id'])
        self.assertEqual(studio.rows('recording', 'SELECT COUNT(*) FROM sessions'), [(1,)])
