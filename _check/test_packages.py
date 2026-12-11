"""导入与撤销回归：临时目录、模拟社区下载，不接触 Steam。"""
import base64
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library_packages as packages


def lua(appid='42', gid='1234567890123'):
    return ('addappid(%s)\naddappid(43, 1, "%s")\n--setManifestid(43, "%s")\n' % (appid, 'a'*64, gid)).encode()


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return base64.b64encode(out.getvalue()).decode()


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dirs = [self.root/'lua', self.root/'stplug-in']
        self.cache, self.backup = self.root/'cache', self.root/'backup'
        for d in self.dirs + [self.cache]:
            d.mkdir()
        packages.PLANS.clear()

    def preview(self, files=None, **kw):
        return packages.preview_package(archive(files or {'game.lua': lua()}), self.dirs, self.cache, **kw)

    def apply(self, plan, replace=False):
        return packages.apply_package(plan['token'], replace, self.dirs, self.cache, self.backup)

    def test_standalone_auto_identifies_and_reports_missing(self):
        p = packages.preview_package(base64.b64encode(lua()).decode(), self.dirs, self.cache, 'my game.lua')
        self.assertEqual(p['games'][0]['appid'], '42')
        self.assertEqual(p['missing'], ['43_1234567890123.manifest'])
        self.assertFalse((self.dirs[0]/'42.lua').exists())

    def test_keyed_main_id_quotes_comments_and_spacing(self):
        text = "--[[package notes\nnot executable Lua\n]]\naddappid (42, 1, '" + 'b'*64 + "');\nsetManifestid (43, '1234567890123');\n"
        p = self.preview({'community.lua': text.encode()})
        self.assertEqual(p['games'][0]['appid'], '42')
        self.assertEqual(p['missing'], ['43_1234567890123.manifest'])

    def test_community_subfolders_documents_and_extra_manifest(self):
        p = self.preview({'release/config/game.lua': lua(), 'README.md': b'help', 'unused.dll': b'ignore', 'x/43_1234567890123.manifest': b'data', 'x/99_9999999999999.manifest': b'other'})
        self.assertEqual(p['ignored'], 3)
        self.assertEqual(p['missing'], [])
        self.apply(p)
        self.assertTrue((self.cache/'43_1234567890123.manifest').exists())
        self.assertFalse((self.cache/'99_9999999999999.manifest').exists())

    def test_wrong_card_and_numeric_filename_are_rejected(self):
        with self.assertRaisesRegex(ValueError, '当前选择'):
            self.preview(target='99')
        with self.assertRaisesRegex(ValueError, '文件名'):
            self.preview({'99.lua': lua()})

    def test_unsafe_paths_and_executable_lua_are_rejected(self):
        for filename in ['../42.lua', '/42.lua', 'C:/42.lua', 'nested/../../42.lua']:
            with self.subTest(filename=filename), self.assertRaisesRegex(ValueError, '路径'):
                self.preview({filename: lua()})
        with self.assertRaisesRegex(ValueError, '语句'):
            self.preview({'game.lua': lua()+b'os.execute("echo bad")\n'})

    def test_replace_requires_opt_in_and_undo_restores_both_targets(self):
        old = lua(gid='9999999999999')
        for d in self.dirs:
            (d/'42.lua').write_bytes(old)
        p = self.preview()
        self.assertTrue(p['games'][0]['changed'])
        self.assertEqual(p['games'][0]['changed_refs'], 1)
        with self.assertRaisesRegex(ValueError, '勾选'):
            self.apply(p)
        r = self.apply(p, True)
        self.assertTrue((self.backup/r['undo']/'index.json').exists())
        packages.undo_package(r['undo'], self.dirs, self.cache, self.backup)
        for d in self.dirs:
            self.assertEqual((d/'42.lua').read_bytes(), old)
        with self.assertRaisesRegex(ValueError, '已经撤销'):
            packages.undo_package(r['undo'], self.dirs, self.cache, self.backup)

    def test_lua_only_retains_existing_cache_and_unrelated_files(self):
        (self.cache/'43_1234567890123.manifest').write_bytes(b'current')
        (self.dirs[0]/'99.lua').write_bytes(lua('99'))
        p = self.preview()
        self.assertEqual(p['games'][0]['cached'], 1)
        self.assertEqual(p['missing'], [])
        self.apply(p)
        self.assertEqual((self.cache/'43_1234567890123.manifest').read_bytes(), b'current')
        self.assertTrue((self.dirs[0]/'99.lua').exists())

    def test_undo_removes_new_files_and_preserves_preexisting_cache(self):
        r = self.apply(self.preview({'game.lua': lua(), '43_1234567890123.manifest': b'new'}))
        packages.undo_package(r['undo'], self.dirs, self.cache, self.backup)
        self.assertFalse((self.dirs[0]/'42.lua').exists())
        self.assertFalse((self.dirs[1]/'42.lua').exists())
        self.assertFalse((self.cache/'43_1234567890123.manifest').exists())

    def test_undo_does_not_overwrite_later_edits(self):
        r = self.apply(self.preview())
        (self.dirs[0]/'42.lua').write_bytes(b'newer edit')
        with self.assertRaisesRegex(ValueError, '后续修改'):
            packages.undo_package(r['undo'], self.dirs, self.cache, self.backup)
        self.assertEqual((self.dirs[0]/'42.lua').read_bytes(), b'newer edit')

    def test_changed_local_files_and_changed_roots_invalidate_preview(self):
        p = self.preview()
        (self.dirs[0]/'42.lua').write_bytes(lua())
        with self.assertRaisesRegex(ValueError, '本地配置发生变化'):
            self.apply(p, True)
        with self.assertRaisesRegex(ValueError, '目录已改变'):
            packages.apply_package(p['token'], True, [self.root/'different'], self.cache, self.backup)

    def test_expired_and_reused_plans_are_rejected(self):
        p = self.preview()
        packages.PLANS[p['token']]['at'] -= 901
        with self.assertRaisesRegex(ValueError, '过期'):
            self.apply(p)
        p = self.preview(); self.apply(p)
        with self.assertRaisesRegex(ValueError, '过期'):
            self.apply(p, True)

    def test_write_failure_rolls_back(self):
        old = lua(gid='9999999999999')
        for d in self.dirs:
            (d/'42.lua').write_bytes(old)
        original = packages.atomic_write
        count = 0
        def fail_second(path, data):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('simulated write failure')
            original(path, data)
        with patch.object(packages, 'atomic_write', side_effect=fail_second), self.assertRaises(OSError):
            self.apply(self.preview(), True)
        self.assertEqual((self.dirs[0]/'42.lua').read_bytes(), old)
        self.assertEqual((self.dirs[1]/'42.lua').read_bytes(), old)

    def test_export_roundtrip_is_valid_zip_without_secrets(self):
        self.apply(self.preview({'game.lua': lua(), '43_1234567890123.manifest': b'data'}))
        out = packages.export_package(['42'], self.dirs, self.cache)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(out['data']))) as z:
            self.assertEqual(set(z.namelist()), {'games/42.lua','manifests/43_1234567890123.manifest','package.json'})
        p = packages.preview_package(out['data'], self.dirs, self.cache)
        self.assertEqual(p['missing'], [])

    def test_shared_depot_multiple_game_gids_are_kept(self):
        p = self.preview({'one.lua': lua('42'), 'two.lua': lua('44','9999999999999'), '43_1234567890123.manifest': b'a', '43_9999999999999.manifest': b'b'})
        self.assertEqual(p['missing'], [])
        self.apply(p)
        self.assertEqual(len(list(self.cache.glob('*.manifest'))), 2)

    def test_duplicate_game_conflicts_and_empty_manifests(self):
        with self.assertRaisesRegex(ValueError, '两份不同'):
            self.preview({'one.lua': lua(), 'two.lua': lua(gid='9999999999999')})
        with self.assertRaisesRegex(ValueError, '为空'):
            self.preview({'game.lua': lua(), '43_1234567890123.manifest': b''})

    def test_zip_expansion_and_file_count_limits(self):
        with patch.object(packages, 'MAX_EXPANDED', 20), self.assertRaisesRegex(ValueError, '16 MB'):
            self.preview()
        with patch.object(packages, 'MAX_FILES', 1), self.assertRaisesRegex(ValueError, '文件过多'):
            self.preview({'game.lua': lua(), 'README': b'docs'})

    def test_manifest_only_fallback_retains_local_lua(self):
        for d in self.dirs:
            (d/'42.lua').write_bytes(lua())
        p = self.preview({'43_1234567890123.manifest': b'data'}, target='42', fallback_lua=('42.lua', lua()))
        self.assertEqual(p['missing'], [])
        self.assertEqual(p['games'][0]['changed'], False)
        r = self.apply(p, True)
        self.assertEqual(r['files'], 1)
        for d in self.dirs:
            self.assertEqual((d/'42.lua').read_bytes(), lua())

    def test_identical_files_skip_backup_and_windows_lines_parse(self):
        for d in self.dirs:
            (d/'42.lua').write_bytes(lua())
        r = self.apply(self.preview(), True)
        self.assertEqual(r['files'], 0)
        self.assertEqual(r['undo'], '')
        self.assertEqual(packages.refs(lua().decode().replace('\n','\r\n')), {'43':'1234567890123'})

    def test_unknown_backup_is_rejected(self):
        with self.assertRaisesRegex(ValueError, '标识'):
            packages.undo_package('../anything', self.dirs, self.cache, self.backup)

    def test_symlink_is_rejected(self):
        try:
            (self.dirs[0]/'42.lua').symlink_to(self.root/'elsewhere')
        except OSError as error:
            if getattr(error, 'winerror', None) == 1314:
                self.skipTest('Windows 未授予创建符号链接权限，未验证真实链接夹具')
            raise
        with self.assertRaisesRegex(ValueError, '符号链接'):
            self.preview()


if __name__ == '__main__':
    unittest.main()
