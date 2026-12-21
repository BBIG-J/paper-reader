# -*- coding: utf-8 -*-
"""MinerU 配置边界回归测试（不依赖网络或实际服务）。

运行：
    python tests/test_mineru_config.py
"""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ENV_KEY = "PAPER_READER_MINERU_URL"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mineru = _load("paper_reader_mineru_parse_test", ROOT / "scripts" / "mineru_parse.py")
check_env = _load("paper_reader_check_env_test", ROOT / "scripts" / "check_env.py")


class MinerUConfigTests(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get(ENV_KEY)
        os.environ.pop(ENV_KEY, None)

    def tearDown(self):
        if self._old is None:
            os.environ.pop(ENV_KEY, None)
        else:
            os.environ[ENV_KEY] = self._old

    def test_url_is_required(self):
        with self.assertRaises(RuntimeError):
            mineru._resolve_url()

    def test_url_precedence_and_trailing_slash(self):
        os.environ[ENV_KEY] = "http://env.example:8000/"
        self.assertEqual(mineru._resolve_url(), "http://env.example:8000")
        self.assertEqual(mineru._resolve_url("http://cli.example:9000/"),
                         "http://cli.example:9000")

    def test_probe_disabled_without_configuration_touches_no_network(self):
        with mock.patch.object(mineru, "http",
                               side_effect=AssertionError("network must not be called")):
            info = mineru.probe()
        self.assertFalse(info["ok"])
        self.assertFalse(info["configured"])
        self.assertIsNone(info["url"])
        self.assertIn("未配置", info["error"])

    def test_probe_configured_but_unreachable_returns_error(self):
        os.environ[ENV_KEY] = "http://127.0.0.1:1"
        with mock.patch.object(mineru, "http", side_effect=OSError("connection refused")):
            info = mineru.probe()
        self.assertFalse(info["ok"])
        self.assertTrue(info["configured"])
        self.assertEqual(info["url"], "http://127.0.0.1:1")
        self.assertIn("connection refused", info["error"])

    def test_check_env_skips_probe_without_configuration(self):
        with mock.patch.object(check_env.subprocess, "run",
                               side_effect=AssertionError("subprocess must not be called")):
            info = check_env.probe_mineru(sys.executable)
        self.assertFalse(info["ok"])
        self.assertFalse(info["configured"])

    def test_check_env_configured_spawns_probe(self):
        os.environ[ENV_KEY] = "http://127.0.0.1:8000"
        fake = mock.Mock(stdout='{"ok": true, "configured": true, "url": "http://127.0.0.1:8000"}',
                         stderr="")
        with mock.patch.object(check_env.subprocess, "run", return_value=fake) as run:
            info = check_env.probe_mineru(sys.executable)
        run.assert_called_once()
        self.assertTrue(info["ok"])
        self.assertTrue(info["configured"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
