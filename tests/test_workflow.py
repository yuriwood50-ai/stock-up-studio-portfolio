import ast
import tempfile
import unittest
from pathlib import Path

import demo
from reference_engine import state_manager as state


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.previous = state.DB
        state.DB = self.root / 'test.db'

    def tearDown(self):
        state.DB = self.previous
        self.temp.cleanup()

    def asset(self, name='asset.txt', content='fixture'):
        path = self.root / name
        path.write_text(content, encoding='utf-8')
        return path

    def test_reregister_preserves_confirmed_submission(self):
        path = self.asset()
        asset_id = state.register('batch', path)
        state.update(asset_id, 'SUBMITTED', 'fixture receipt')
        self.assertEqual(state.register('batch', path), asset_id)
        self.assertEqual(state.get(asset_id)['status'], 'SUBMITTED')
        self.assertEqual(len(state.all_assets()), 1)

    def test_same_content_under_new_name_is_rejected(self):
        state.register('batch', self.asset())
        with self.assertRaises(RuntimeError):
            state.register('other-batch', self.asset('renamed.txt'))

    def test_unknown_result_remains_unconfirmed(self):
        asset_id = state.register('batch', self.asset())
        state.update(asset_id, 'SUBMITTING')
        state.update(asset_id, 'UNKNOWN', error='fixture: no receipt')
        self.assertEqual(state.get(asset_id)['status'], 'UNKNOWN')
        self.assertEqual(state.get(asset_id)['last_error'], 'fixture: no receipt')

    def test_v16_classify_blocks_uncertain_retry(self):
        # Extract one actual production function without importing browser/config modules.
        tree = ast.parse((demo.ROOT / 'reference_engine/safety_16.py').read_text(encoding='utf-8'))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'classify')
        path = self.asset()
        asset_id = state.register('batch', path)
        state.update(asset_id, 'SUBMITTING')
        env = {'inventory': lambda page, url: set(), 'TODO': 'draft', 'WAITING': 'waiting',
               'recover_known_upload': lambda *args: None, 'get': state.get, 'update': state.update}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<reference-classify>', 'exec'), env)
        with self.assertRaisesRegex(RuntimeError, '재업로드 안전 중단'):
            env['classify'](None, self.root, [path], {path.name: asset_id})
        self.assertEqual(state.get(asset_id)['status'], 'UNKNOWN')

    def test_demo_safety_scenarios(self):
        result = demo.simulate()
        got = {c['case']: c['result'] for c in result['scenarios']}
        self.assertEqual(got['동일 이미지 중복 등록'], 'REJECTED')
        self.assertEqual(got['제출 완료 파일 재등록'], 'SUBMITTED')
        self.assertEqual(got['제출 완료 → 이전 상태 되돌리기'], 'BLOCKED')
        self.assertEqual(got['결과 불명확(영수증 없음)'], 'UNKNOWN')
        self.assertEqual(result['submitted'], 3)

    def test_rejected_duplicate_leaves_original_untouched(self):
        original = self.asset('a.txt')
        asset_id = state.register('batch', original)
        state.update(asset_id, 'SUBMITTED', 'receipt')
        with self.assertRaises(RuntimeError):
            state.register('other', self.asset('b.txt'))
        row = state.get(asset_id)
        self.assertEqual((row['batch'], row['filename'], row['status']), ('batch', 'a.txt', 'SUBMITTED'))
        self.assertEqual(len(state.all_assets()), 1)

    def test_same_batch_different_content_same_name_is_not_merged(self):
        a = state.register('batch', self.asset('x.txt', 'one'))
        with self.assertRaises(Exception):
            state.register('batch', self.asset('x.txt', 'two'))
        self.assertEqual(len(state.all_assets()), 1)
        self.assertEqual(state.get(a)['status'], 'READY')

    def test_submitted_cannot_move_backward(self):
        asset_id = state.register('batch', self.asset())
        state.update(asset_id, 'SUBMITTED', 'receipt')
        for status in ('READY', 'UPLOADING', 'SUBMITTING', 'UNKNOWN'):
            with self.assertRaises(RuntimeError):
                state.update(asset_id, status)
        row = state.get(asset_id)
        self.assertEqual((row['status'], row['evidence']), ('SUBMITTED', 'receipt'))

    def test_submitted_allows_forward_and_same_status(self):
        asset_id = state.register('batch', self.asset())
        state.update(asset_id, 'SUBMITTED', 'receipt')
        state.update(asset_id, 'SUBMITTED', 'receipt re-verified')
        state.update(asset_id, 'APPROVED')
        self.assertEqual(state.get(asset_id)['status'], 'APPROVED')
        with self.assertRaises(RuntimeError):
            state.update(asset_id, 'READY')

    def test_force_allows_explicit_recovery(self):
        asset_id = state.register('batch', self.asset())
        state.update(asset_id, 'SUBMITTED', 'receipt')
        state.update(asset_id, 'UNKNOWN', error='manual recovery', force=True)
        self.assertEqual(state.get(asset_id)['status'], 'UNKNOWN')

    def test_demo_repeats_without_persistent_db(self):
        for _ in range(2):
            result = demo.simulate()
            self.assertEqual(result['submitted'], 3)
            self.assertTrue(all(r['status'] == 'SUBMITTED' for r in result['assets']))
            self.assertEqual(state.DB, self.root / 'test.db')
        self.assertFalse((demo.ROOT / 'reference_engine/studio.db').exists())


if __name__ == '__main__':
    unittest.main()
