"""候选来源回归：模拟 GitHub 元数据和下载，真实预检/导入只写临时目录。"""
import base64
import io
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import community_sources as sources
import library_packages as packages
from test_packages import lua, archive

SHA = 'a' * 40
TREE = 'b' * 40


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dirs = [self.root/'lua', self.root/'stplug-in']
        self.cache = self.root/'cache'
        for directory in self.dirs + [self.cache]:
            directory.mkdir()
        sources.CHOICES.clear()
        packages.PLANS.clear()

    def metadata(self, paths, **extra):
        return [{'commit': {'sha': SHA, 'commit': {'tree': {'sha': TREE}, 'author': {'date': '2026-12-10T10:00:00Z'}}}},
                {'tree': [{'type':'blob', 'path':p} for p in paths], **extra}]

    def candidate(self, lua_count=1):
        def found(repo):
            return {'repo':repo, 'status':'found', 'sha':SHA, 'lua':lua_count, 'manifests':1,
                    'kind':'both' if lua_count else 'manifest'}
        with patch.object(sources, 'probe', side_effect=lambda appid, repo: found(repo)):
            result = sources.search('42', [], self.dirs)
        return result['results'][0]['candidate'], result

    def download(self, token, files):
        raw = base64.b64decode(archive(files))
        with patch.object(sources.urllib.request, 'urlopen', return_value=io.BytesIO(raw)) as get:
            result = sources.preview(token, self.dirs, self.cache)
        return result, get

    def test_builtin_repos_and_custom_deduplication(self):
        self.assertEqual(sources.BUILTINS[:2], ('Auiowu/ManifestAutoUpdate', 'Satisl/MAU'))
        self.assertEqual(sources.validate_custom(['x/y', 'X/Y', sources.BUILTINS[0]]), ['x/y'])

    def test_custom_rejects_urls_paths_and_excess(self):
        for custom in (['https://github.com/a/b'], ['a/../b'], ['a/b?x=1'], ['a/b']*6, 'a/b'):
            with self.assertRaises(ValueError):
                sources.validate_custom(custom)

    def test_probe_classifies_real_tree_and_update(self):
        with patch.object(sources, 'request_json', side_effect=self.metadata(['nested/42.lua','x/43_1234567890123.manifest','README.md'])) as get:
            result = sources.probe('42', 'x/y')
        self.assertEqual((result['kind'], result['lua'], result['manifests']), ('both', 1, 1))
        self.assertIn('2026-12-10', result['updated_at'])
        self.assertEqual(get.call_args_list[1].args[0], 'x/y/git/trees/'+TREE+'?recursive=1')

    def test_lua_manifest_other_are_separate(self):
        for paths, kind in [(['x.lua'],'lua'), (['43_1234567890123.manifest'],'manifest'), (['depotkeys.json'],'other')]:
            with patch.object(sources, 'request_json', side_effect=self.metadata(paths)):
                self.assertEqual(sources.probe('42','x/y')['kind'], kind)

    def test_absent_differs_from_rate_limit(self):
        for status, expected in [(404,'absent'), (403,'error'), (429,'error')]:
            with patch.object(sources, 'request_json', side_effect=urllib.error.HTTPError('https://api.github.com',status,'test',None,None)):
                result = sources.probe('42','x/y')
            self.assertEqual(result['status'], expected)
            if status != 404:
                self.assertIn('限流', result['detail'])

    def test_truncated_and_invalid_commit_not_candidates(self):
        for payloads in (self.metadata([], truncated=True), [{'commit':{'sha':'bad'}}]):
            with patch.object(sources, 'request_json', side_effect=payloads):
                self.assertEqual(sources.probe('42','x/y')['status'], 'error')

    def test_search_is_read_only_and_issues_bound_tokens(self):
        token, result = self.candidate()
        self.assertEqual(result['found'], 3)
        self.assertTrue(result['results'][0]['can_preview'])
        self.assertNotIn('sha', result['results'][0])
        self.assertFalse(list(self.dirs[0].iterdir()))
        self.assertEqual(sources.CHOICES[token]['roots'], tuple(map(str, self.dirs)))

    def test_manifest_requires_existing_lua(self):
        token, result = self.candidate(0)
        self.assertFalse(result['results'][0]['can_preview'])
        with self.assertRaisesRegex(ValueError, '先导入'):
            sources.preview(token, self.dirs, self.cache)

    def test_selected_zip_uses_immutable_commit_then_real_preflight(self):
        token, _ = self.candidate()
        plan, get = self.download(token, {'nested/game.lua':lua(), 'nested/43_1234567890123.manifest':b'data'})
        self.assertTrue(get.call_args.args[0].full_url.endswith('/zip/'+SHA))
        self.assertEqual(plan['source'], sources.BUILTINS[0])
        self.assertFalse((self.dirs[0]/'42.lua').exists())
        packages.apply_package(plan['token'], False, self.dirs, self.cache, self.root/'backup')
        self.assertEqual((self.dirs[0]/'42.lua').read_bytes(), lua())

    def test_manifest_only_preserves_lua_and_matches_gid(self):
        for directory in self.dirs:
            (directory/'42.lua').write_bytes(lua())
        token, result = self.candidate(0)
        self.assertTrue(result['results'][0]['can_preview'])
        plan, _ = self.download(token, {'x/43_1234567890123.manifest':b'data', 'x/99_1234567890123.manifest':b'extra'})
        self.assertTrue(plan['using_local_lua'])
        self.assertEqual(plan['missing'], [])
        self.assertEqual(plan['ignored'], 1)

    def test_divergent_local_lua_cannot_be_silently_replaced(self):
        for n, directory in enumerate(self.dirs):
            (directory/'42.lua').write_bytes(lua(gid=str(1234567890123+n)))
        token, _ = self.candidate(0)
        with self.assertRaisesRegex(ValueError, '不一致'):
            sources.preview(token, self.dirs, self.cache)

    def test_wrong_appid_zip_is_rejected(self):
        token, _ = self.candidate()
        with self.assertRaisesRegex(ValueError, '当前选择'):
            self.download(token, {'game.lua':lua('99')})

    def test_expired_token_and_changed_directory_rejected(self):
        token, _ = self.candidate()
        with self.assertRaisesRegex(ValueError, '目录'):
            sources.preview(token, [self.root/'other'], self.cache)
        sources.CHOICES[token]['at'] = time.time()-901
        with self.assertRaisesRegex(ValueError, '过期'):
            sources.preview(token, self.dirs, self.cache)

    def test_download_failure_and_size_limit_are_readable(self):
        token, _ = self.candidate()
        with patch.object(sources.urllib.request, 'urlopen', side_effect=OSError()), self.assertRaisesRegex(ValueError, '手动导入'):
            sources.preview(token, self.dirs, self.cache)
        with patch.object(packages, 'MAX_PACKAGE', 2), patch.object(sources.urllib.request, 'urlopen', return_value=io.BytesIO(b'long')), self.assertRaisesRegex(ValueError, '8 MB'):
            sources.preview(token, self.dirs, self.cache)

    def test_invalid_appid_is_rejected_before_network(self):
        with patch.object(sources, 'probe') as probe:
            for appid in ('', '../42', '42?x=1', '9'*13):
                with self.assertRaises(ValueError):
                    sources.search(appid, [], self.dirs)
            probe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
