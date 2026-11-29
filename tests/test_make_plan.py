"""make_plan 的命名与场次规则测试：清理非法字符、目录层级、分类去向。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import make_plan as mp


class ComponentTests(unittest.TestCase):
    def test_replaces_illegal_characters(self):
        self.assertEqual(mp.component('a:b'), 'a b')
        self.assertEqual(mp.component('示例/曲'), '示例 曲')

    def test_strips_surrounding_space_and_trailing_dots(self):
        self.assertEqual(mp.component('  示例曲. '), '示例曲')

    def test_prefixes_reserved_device_names(self):
        self.assertEqual(mp.component('CON'), '_CON')
        self.assertEqual(mp.component('nul'), '_nul')

    def test_rejects_blank(self):
        for value in ('', '   ', None, 123):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                mp.component(value)


class ValidDateTests(unittest.TestCase):
    def test_accepts_exact_format(self):
        self.assertTrue(mp.valid_date('20261018', '%Y%m%d'))
        self.assertTrue(mp.valid_date('20261018_192312', '%Y%m%d_%H%M%S'))

    def test_rejects_other_shapes(self):
        self.assertFalse(mp.valid_date('2026-10-18', '%Y%m%d'))
        self.assertFalse(mp.valid_date('20261332', '%Y%m%d'))
        self.assertFalse(mp.valid_date(None, '%Y%m%d'))


class ProfilesTests(unittest.TestCase):
    def test_single_event_keeps_root(self):
        self.assertEqual(mp.profiles_for({'artist': '示例甲'}), {'': ('示例甲', '', None)})

    def test_missing_artist_falls_back(self):
        self.assertEqual(mp.profiles_for({}), {'': ('未知艺人', '', None)})

    def test_mixed_events_build_artist_date_folder(self):
        requested = {'events': {'a': {'artist': '示例甲', 'date': '2026-10-18', 'city': '上海',
                                      'venue': '示例体育馆', 'session': '晚场', 'evidence': '用户确认'}}}
        artist, folder, date = mp.profiles_for(requested)['a']
        self.assertEqual(artist, '示例甲')
        self.assertEqual(folder, '示例甲/2026-10-18_上海_示例体育馆_晚场')
        self.assertEqual(date, '2026-10-18')

    def test_missing_evidence_is_rejected(self):
        requested = {'events': {'a': {'artist': '示例甲', 'date': '2026-10-18'}}}
        with self.assertRaises(RuntimeError):
            mp.profiles_for(requested)

    def test_colliding_folders_are_rejected(self):
        event = {'artist': '示例甲', 'date': '2026-10-18', 'city': '上海', 'evidence': '用户确认'}
        with self.assertRaises(RuntimeError):
            mp.profiles_for({'events': {'a': dict(event), 'b': dict(event)}})

    def test_empty_events_is_rejected(self):
        with self.assertRaises(RuntimeError):
            mp.profiles_for({'events': {}})


class DestinationTests(unittest.TestCase):
    def test_song_uses_timestamp_artist_title(self):
        target = mp.destination('20261018_192312.MP4', '20261018_192312.MP4',
                                {'kind': 'song', 'title': '示例曲'}, '示例甲', '')
        self.assertEqual(target, '20261018_192312_示例甲_示例曲.MP4')

    def test_talk_and_stage_get_prefix(self):
        talk = mp.destination('20261018_195845.mp4', '20261018_195845.mp4',
                              {'kind': 'talk', 'title': '成员游戏互动'}, '示例甲', '')
        stage = mp.destination('20261018_200100.mp4', '20261018_200100.mp4',
                               {'kind': 'stage', 'title': '灯光过场'}, '示例甲', '')
        self.assertEqual(talk, '20261018_195845_示例甲_Talk_成员游戏互动.mp4')
        self.assertEqual(stage, '20261018_200100_示例甲_舞台_灯光过场.mp4')

    def test_edited_goes_under_folder_and_keeps_name(self):
        target = mp.destination('剪好的成片.mp4', '剪好的成片.mp4', {'kind': 'edited'},
                                '示例甲', '示例甲/2026-10-18_上海_示例体育馆_晚场')
        self.assertEqual(target, '示例甲/2026-10-18_上海_示例体育馆_晚场/已编辑/剪好的成片.mp4')

    def test_keep_stays_put(self):
        self.assertEqual(mp.destination('a.mp4', 'x/a.mp4', {'kind': 'keep'}, '示例甲', ''), 'x/a.mp4')

    def test_doubt_goes_to_reason_folder(self):
        target = mp.destination('CAM104.MP4', 'CAM104.MP4',
                                {'kind': 'doubt', 'reason': '曲目过短'}, '示例甲', '')
        self.assertEqual(target, 'ai判断存疑/过短难辨/CAM104_示例甲_存疑_曲目过短.MP4')

    def test_song_without_timestamp_becomes_doubt(self):
        target = mp.destination('CAM104.MP4', 'CAM104.MP4',
                                {'kind': 'song', 'title': '示例曲'}, '示例甲', '')
        self.assertEqual(target, 'ai判断存疑/时间戳或机位/CAM104_示例甲_存疑_时间戳或机位.MP4')

    def test_unknown_doubt_reason_is_rejected(self):
        with self.assertRaises(RuntimeError):
            mp.destination('CAM104.MP4', 'CAM104.MP4',
                           {'kind': 'doubt', 'reason': '我瞎写的'}, '示例甲', '')

    def test_camera_tag_is_appended(self):
        target = mp.destination('20261018_192312.mp4', '20261018_192312.mp4',
                                {'kind': 'song', 'title': '示例曲', 'camera': '大屏'}, '示例甲', '')
        self.assertEqual(target, '20261018_192312_示例甲_示例曲_大屏.mp4')


class PlanIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = (base / '媒体').resolve()
        self.root.mkdir()
        (self.root / '20261018_192312.MP4').write_bytes(b'fake-media')
        self.output = (base / '预览').resolve()
        self.inventory = {
            'root': str(self.root),
            'assets': [{'path': '20261018_192312.MP4',
                        'identity': {'size': 10, 'mtime_ns': 1, 'sample_sha256': 'x'}}],
            'drafts': {'status': '无剪映草稿', 'inspected': 0, 'unreadable': [], 'scope': {},
                       'exact': {}, 'possible': {}, 'roots': []},
            'skipped': [],
        }
        self.decisions = {'label': '测试', 'artist': '示例甲',
                          'assets': [{'path': '20261018_192312.MP4', 'kind': 'song',
                                      'title': '示例曲', 'detail': '单测'}]}

    def tearDown(self):
        self._tmp.cleanup()

    def run_plan(self):
        inventory_path = self.output.parent / 'inventory.json'
        decisions_path = self.output.parent / 'decisions.json'
        inventory_path.write_text(json.dumps(self.inventory, ensure_ascii=False), encoding='utf-8')
        decisions_path.write_text(json.dumps(self.decisions, ensure_ascii=False), encoding='utf-8')
        argv = ['make_plan.py', str(inventory_path), str(decisions_path), str(self.output)]
        with mock.patch.object(sys, 'argv', argv):
            mp.main()
        return json.loads((self.output / 'plan.json').read_text(encoding='utf-8'))

    def test_plan_renames_into_song_name(self):
        plan = self.run_plan()
        self.assertEqual(plan['targets'], {'20261018_192312.MP4': '20261018_192312_示例甲_示例曲.MP4'})

    def test_preview_markdown_is_written(self):
        self.run_plan()
        report = (self.output / '整理预览.md').read_text(encoding='utf-8')
        self.assertIn('20261018_192312_示例甲_示例曲.MP4', report)

    def test_output_inside_media_directory_is_rejected(self):
        self.output = self.root / '预览'
        with self.assertRaises(RuntimeError):
            self.run_plan()


if __name__ == '__main__':
    unittest.main()
