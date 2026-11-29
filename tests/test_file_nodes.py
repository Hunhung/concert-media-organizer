"""file_nodes 的纯函数测试：路径安全、Windows 命名、台账节点、身份校验。"""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import file_nodes as fn


class SafePathTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def test_accepts_nested_relative_path(self):
        self.assertEqual(fn.safe_path(self.root, '场次/歌曲.mp4'), self.root / '场次' / '歌曲.mp4')

    def test_rejects_empty(self):
        with self.assertRaises(RuntimeError):
            fn.safe_path(self.root, '')

    def test_rejects_absolute_path(self):
        with self.assertRaises(RuntimeError):
            fn.safe_path(self.root, 'C:/媒体/a.mp4')

    def test_rejects_parent_traversal(self):
        with self.assertRaises(RuntimeError):
            fn.safe_path(self.root, '../a.mp4')


class ValidateDestinationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, name, source='a.mp4'):
        fn.validate_destination(self.root / source, self.root / name, self.root)

    def test_accepts_normal_name(self):
        self.check('20261018_192312_示例甲_示例曲.mp4')

    def test_rejects_extension_change(self):
        with self.assertRaises(RuntimeError):
            self.check('a.mov')

    def test_rejects_reserved_device_name(self):
        for name in ('CON.mp4', 'nul.mp4', 'COM1.mp4'):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                self.check(name)

    def test_rejects_illegal_characters(self):
        # ':' 会在构造路径时先被 safe_path 的绝对路径校验挡住，这里测另外两个 Windows 非法字符
        for name in ('a?.mp4', 'a|b.mp4'):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                self.check(name)

    def test_rejects_trailing_dot_or_space_in_directory(self):
        for name in ('x. /a.mp4', 'x./a.mp4'):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                self.check(name)

    def test_rejects_overlong_segment(self):
        with self.assertRaises(RuntimeError):
            self.check('a' * 300 + '.mp4')


class VacantTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def test_rejects_occupied_target(self):
        (self.root / 'a.mp4').write_text('x')
        with self.assertRaises(RuntimeError):
            fn.vacant(self.root, self.root / 'a.mp4')

    def test_rejects_file_as_parent(self):
        (self.root / 'x').write_text('x')
        with self.assertRaises(RuntimeError):
            fn.vacant(self.root, self.root / 'x' / 'y.mp4')

    def test_accepts_free_target(self):
        fn.vacant(self.root, self.root / '新目录' / 'a.mp4')


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def test_identity_changes_with_content(self):
        path = self.root / 'a.mp4'
        path.write_bytes(b'AAA')
        first = fn.identity(path)
        path.write_bytes(b'BBB')
        second = fn.identity(path)
        self.assertNotEqual(first['sample_sha256'], second['sample_sha256'])

    def test_check_file_rejects_changed_content(self):
        path = self.root / 'a.mp4'
        path.write_bytes(b'AAA')
        expected = fn.identity(path)
        path.write_bytes(b'BBB')
        with self.assertRaises(RuntimeError):
            fn.check_file(path, expected)

    def test_check_file_rejects_missing(self):
        with self.assertRaises(RuntimeError):
            fn.check_file(self.root / 'missing.mp4', {})


class NodeTests(unittest.TestCase):
    def test_requires_label(self):
        with self.assertRaises(RuntimeError):
            fn.node('   ', [])

    def test_snapshot_follows_chain(self):
        state = {'files': {'a.mp4': {}, 'b.mp4': {}}, 'introduced': [],
                 'nodes': [{'label': '整理前', 'changes': []},
                           {'label': '第一轮', 'changes': [{'file': 'a.mp4', 'from': 'a.mp4', 'to': 'x/a.mp4'}]}]}
        self.assertEqual(fn.snapshot(state), {'a.mp4': 'x/a.mp4', 'b.mp4': 'b.mp4'})

    def test_snapshot_rejects_discontinuous_chain(self):
        state = {'files': {'a.mp4': {}}, 'introduced': [],
                 'nodes': [{'label': '整理前', 'changes': []},
                           {'label': '第一轮', 'changes': [{'file': 'a.mp4', 'from': 'wrong.mp4', 'to': 'x/a.mp4'}]}]}
        with self.assertRaises(RuntimeError):
            fn.snapshot(state)

    def test_snapshot_respects_node_index(self):
        state = {'files': {'a.mp4': {}}, 'introduced': [],
                 'nodes': [{'label': '整理前', 'changes': []},
                           {'label': '第一轮', 'changes': [{'file': 'a.mp4', 'from': 'a.mp4', 'to': 'x/a.mp4'}]}]}
        self.assertEqual(fn.snapshot(state, 0), {'a.mp4': 'a.mp4'})


class ConsoleTests(unittest.TestCase):
    def test_use_tolerant_console_is_idempotent(self):
        # 英文 Windows 的控制台编码装不下中文，这一步保证脚本不会直接崩
        fn.use_tolerant_console()
        fn.use_tolerant_console()


class ChangesTests(unittest.TestCase):
    def test_only_reports_changed_entries(self):
        current = {'a': 'a.mp4', 'b': 'b.mp4'}
        destinations = {'a': 'a.mp4', 'b': 'x/b.mp4'}
        self.assertEqual(fn.changes_for(current, destinations),
                         [{'file': 'b', 'from': 'b.mp4', 'to': 'x/b.mp4'}])

    def test_returns_empty_when_nothing_moves(self):
        self.assertEqual(fn.changes_for({'a': 'a.mp4'}, {'a': 'a.mp4'}), [])


class FingerprintTests(unittest.TestCase):
    def test_ignores_key_order(self):
        self.assertEqual(fn.fingerprint({'a': 1, 'b': 2}), fn.fingerprint({'b': 2, 'a': 1}))

    def test_changes_with_value(self):
        self.assertNotEqual(fn.fingerprint({'a': 1}), fn.fingerprint({'a': 2}))


if __name__ == '__main__':
    unittest.main()
