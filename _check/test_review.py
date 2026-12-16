"""本轮状态与搜索回归测试：临时目录、模拟网络，不接触真实 Steam。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SANDBOX = tempfile.TemporaryDirectory(prefix="su-review-")
os.environ["SM_STEAM_DIR"] = str(Path(SANDBOX.name) / "steam")
os.environ["SM_STATE_DIR"] = str(Path(SANDBOX.name) / "state")
sys.path.insert(0, str(ROOT))
import agent


class ReviewTests(unittest.TestCase):
    def setUp(self):
        agent.JOBS.clear()

    def run_job(self, output, lua=True):
        agent.JOBS["test"] = {"appid": "1", "started": time.time()}
        with patch.object(agent.engine, "probe_key", return_value=(True, "ok")), \
                patch.object(agent.engine, "process_appid", side_effect=lambda *a, **kw: print(output)), \
                patch.object(agent, "inspect", return_value={"lua": lua}), \
                patch.object(agent, "_remember_name"):
            agent.run_job("test", "dummy", "1")
        return agent.JOBS["test"]

    def test_metadata_failure_is_not_success(self):
        self.assertEqual(self.run_job("[错误] 获取信息失败")["state"], "error")

    def test_partial_download_is_partial(self):
        result = self.run_job("完成：2/5 个清单就绪")
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["summary"]["retry_target"], "1")

    def test_missing_configuration_is_failure(self):
        self.assertEqual(self.run_job("完成：5/5 个清单就绪", lua=False)["state"], "error")

    def test_missing_keys_is_partial(self):
        self.assertEqual(self.run_job("完成：5/5 个清单就绪\n有 1 个 depot 查不到密钥")["state"], "partial")

    def test_complete_is_success(self):
        self.assertEqual(self.run_job("完成：5/5 个清单就绪")["state"], "done")

    def test_old_manifest_and_cleaned_cache_are_not_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            lua = root / "lua"; lua.mkdir()
            cache = root / "cache"; cache.mkdir()
            (root / "steamapps").mkdir()
            (lua / "1.lua").write_text('addappid(10, 1, "' + 'a' * 64 + '")\n--addappid(10, 1, "1234567890123")\n', encoding="utf-8")
            (cache / "10_9999999999999.manifest").write_bytes(b"old cache")
            (root / "steamapps" / "appmanifest_1.acf").write_text('"StateFlags" "4"', encoding="utf-8")
            with patch.object(agent.engine, "LUA_DIR_OST", str(lua)), patch.object(agent.engine, "STPLUGIN_DIR", str(root / "other")), patch.object(agent.engine, "DEFAULT_DIR", str(cache)), patch.object(agent.engine, "STEAM_DIR", str(root)):
                result = agent.inspect("1")
            self.assertEqual(result["manifests"], 0)
            self.assertTrue(result["installed"])
            self.assertFalse(result["attention"])

    def test_name_search_normalizes_and_deduplicates(self):
        response = {"items": [{"id": 413150, "name": "星露谷物语", "tiny_image": "https://cdn.steamstatic.com/a.jpg"}, {"id": 413150}, {"id": "invalid"}]}
        with patch.object(agent.engine, "http_get", return_value=(200, json.dumps(response).encode())) as get:
            result = agent.search_games("星露谷物语")
        self.assertEqual([r["appid"] for r in result], ["413150"])
        self.assertIn("store.steampowered.com/api/storesearch", get.call_args.args[0])

    def test_imported_configuration_supersedes_old_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'42.lua').write_text("addappid (42, 1, '" + 'a'*64 + "');\n")
            agent.JOBS['old'] = {'appid':'42', 'state':'error', 'finished':time.time()-60}
            with patch.object(agent.engine, 'LUA_DIR_OST', folder), patch.object(agent.engine, 'STPLUGIN_DIR', str(root/'other')), patch.object(agent.engine, 'STEAM_DIR', folder):
                self.assertFalse(agent.inspect('42')['attention'])
                self.assertEqual(agent.inspect('42')['depots'], 1)
                agent.JOBS['old']['finished'] = time.time()+1
                self.assertTrue(agent.inspect('42')['attention'])

    def test_link_search_uses_resolved_id(self):
        with patch.object(agent, "meta_rows", return_value={"413150": {"name": "Stardew Valley", "cover": ""}}):
            self.assertEqual(agent.search_games("https://store.steampowered.com/app/413150/")[0]["appid"], "413150")

    def test_search_failure_is_actionable(self):
        with patch.object(agent.engine, "http_get", return_value=(503, b"")):
            with self.assertRaisesRegex(RuntimeError, "App ID"):
                agent.search_games("星露谷物语")

    def test_no_key_runs_lua_only(self):
        agent.JOBS["nk"] = {"appid": "1", "started": time.time()}
        seen = {}

        def fake_proc(*a, **kw):
            seen.update(kw)
            print("完成：2/2 个清单就绪")

        with patch.object(agent.engine, "process_appid", side_effect=fake_proc), \
                patch.object(agent, "inspect", return_value={"lua": True}), \
                patch.object(agent, "_remember_name"):
            agent.run_job("nk", "", "1")
        self.assertTrue(seen.get("lua_only"))
        self.assertEqual(agent.JOBS["nk"]["state"], "done")
        self.assertIn("内核", agent.JOBS["nk"]["summary"]["message"])

    def test_search_input_limit(self):
        with self.assertRaises(ValueError):
            agent.search_games("x" * 201)


if __name__ == "__main__":
    unittest.main()
