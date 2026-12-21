# -*- coding: utf-8 -*-
"""MinerU 配置边界回归测试（不依赖网络或实际服务）。

运行：
    python tests/test_mineru_config.py
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ENV_KEY = "PAPER_READER_MINERU_URL"


with mock.patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import check_env
    import mineru_parse as mineru
    from task_config import mineru_state_path, upload_receipt_path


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

    def test_configured_address_does_not_activate_or_probe(self):
        os.environ[ENV_KEY] = "http://env.example:8000"
        args = mock.Mock(python=None, chrome=None, no_render=True, temp_dir=None, output_dir=None,
                         memory_dir=None, write_log=False, mineru=False, mineru_url=None, parser=False)
        with (mock.patch.object(check_env, "probe_mineru") as probe,
              mock.patch.object(check_env, "probe_runtime", return_value=("3.13", {"fitz": "1", "pdfplumber": None,
                                                                                 "PIL": None, "playwright": None}))):
            state = check_env.resolve(args)["mineru"]
        probe.assert_not_called()
        self.assertTrue(state["configured"])
        self.assertFalse(state["enabled"])
        self.assertEqual((state["probe"], state["upload"]), ("not_run", "not_attempted"))

    def test_explicit_python_does_not_fall_back(self):
        with (mock.patch.object(check_env, "executable", return_value="explicit-python") as locate,
              mock.patch.object(check_env, "probe_runtime", return_value=("3.13", {"fitz": None}))):
            chosen, version, packages = check_env.select_python("explicit-python")
        locate.assert_called_once_with("explicit-python")
        self.assertEqual(chosen["source"], "--python")
        self.assertIsNone(packages["fitz"])
        self.assertIn("PyMuPDF", chosen["note"])

    def test_saved_config_blocks_disabled_mineru(self):
        payload = {"placeholders": {"PY": sys.executable, "TMP": "task-temp"},
                   "status": {"required_ok": True}, "write_log": False,
                   "mineru": {"configured": True, "enabled": False}}
        with (mock.patch.object(check_env.subprocess, "run") as launch,
              self.assertRaisesRegex(ValueError, "未启用")):
            check_env.run_config(payload, None, ["mineru_parse.py", "--probe"])
        launch.assert_not_called()

    def test_curl_preserves_http_status_in_binary_response(self):
        reply = mock.Mock(returncode=0, stdout=b"PK\x00\ncontents\n403")
        with (mock.patch.object(mineru.shutil, "which", return_value="curl"),
              mock.patch.object(mineru.subprocess, "run", return_value=reply)):
            self.assertEqual(mineru._curl("GET", "http://env.example"), (403, b"PK\x00\ncontents"))

    def test_upload_status_distinguishes_acknowledged_from_unconfirmed(self):
        created = b'{"task_id":"task","files":[{"file_id":"file","upload":{"url":"/upload"}}]}'
        for status, expected in ((200, ["pending_confirmation", "confirmed"]),
                                 (0, ["pending_confirmation"])):
            callback = mock.Mock()
            with (self.subTest(status=status),
                  mock.patch("builtins.open", mock.mock_open(read_data=b"PDF")),
                  mock.patch.object(mineru, "http", side_effect=[(200, created), (status, b""), (500, b"")]),
                  self.assertRaises(RuntimeError)):
                mineru.parse_task("sample.pdf", url="http://env.example", upload_status=callback)
            self.assertEqual([call.args[0] for call in callback.call_args_list], expected)

    def test_upload_to_other_origin_is_blocked_for_task_config(self):
        created = b'{"task_id":"task","files":[{"upload":{"url":"http://other.example/file"}}]}'
        with (mock.patch("builtins.open", mock.mock_open(read_data=b"PDF")),
              mock.patch.object(mineru, "http", return_value=(200, created)) as http,
              self.assertRaisesRegex(RuntimeError, "不同源")):
            mineru.parse_task("sample.pdf", url="http://env.example",
                              pinned_origin=("http", "env.example", 80))
        http.assert_called_once()


class MineruReceiptTests(unittest.TestCase):
    url = "http://mineru.example:8000"

    def setUp(self):
        self.root = Path(tempfile.gettempdir()).resolve() / f"paper-reader-test-{uuid.uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)

    def run_mineru(self, pdf, status_path, probe_info, responses=()):
        env = {ENV_KEY: self.url, "PAPER_READER_MINERU_STATUS_FILE": str(status_path)}
        with (mock.patch.dict(os.environ, env),
              mock.patch.object(sys, "argv", ["mineru_parse.py", str(pdf), "--out", str(self.root)]),
              mock.patch.object(mineru, "probe", return_value=probe_info),
              mock.patch.object(mineru, "http", side_effect=responses) as http,
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            exit_code = mineru.main()
        return exit_code, http.call_args_list, json.loads(status_path.read_text(encoding="utf-8"))

    def check_config(self, *args):
        packages = {name: "test" for name in check_env.PACKAGE_NAMES}
        with (mock.patch.object(check_env, "probe_runtime", return_value=("3.13", packages)),
              contextlib.redirect_stdout(io.StringIO()) as output):
            self.assertEqual(check_env.main(["--json", *map(str, args)]), 0)
        return json.loads(output.getvalue())

    def test_upload_receipt_follows_pdf_content_not_path(self):
        pdf = self.root / "source.pdf"
        content = b"%PDF-1.7\nSynthetic document A\n"
        pdf.write_bytes(content)
        status = self.root / "state" / "status.json"
        ready = {"ok": True, "configured": True, "attempted": True, "reachable": True}
        created = b'{"task_id":"task","files":[{"file_id":"file","upload":{"url":"/upload"}}]}'
        # Fail after the upload acknowledgement; the receipt must survive a parsing failure.
        rc, calls, state = self.run_mineru(pdf, status, ready, [(202, created), (204, b""), (500, b"")])
        digest = hashlib.sha256(content).hexdigest()
        self.assertEqual(rc, 3)
        self.assertEqual(calls[1].args[2], content)
        self.assertEqual(json.loads(calls[0].args[2])["files"][0]["sha256sum"], digest)
        self.assertEqual(state["pdf_sha256"], digest)
        self.assertTrue(state["uploaded"])

        offline = {**ready, "ok": False, "reachable": False, "error": "test service unavailable"}
        pdf.write_bytes(b"%PDF-1.7\nSynthetic document B\n")
        rc, calls, state = self.run_mineru(pdf, status, offline)
        self.assertEqual(rc, 2)
        self.assertEqual(calls, [])
        self.assertNotEqual(state["pdf_sha256"], digest)
        self.assertFalse(state["uploaded"])
        self.assertEqual(state["upload"], "not_attempted")

        renamed = self.root / "renamed.pdf"
        renamed.write_bytes(content)
        _, _, state = self.run_mineru(renamed, status, offline)
        self.assertEqual(state["pdf_sha256"], digest)
        self.assertTrue(state["uploaded"])
        self.assertEqual(state["upload"], "not_attempted")

    def test_resaving_config_retains_task_receipts_for_each_service(self):
        config = self.root / "task.json"
        save = ("--save-config", config, "--python", sys.executable)
        original = self.check_config(*save, "--mineru", "--mineru-url", self.url)
        task_id = original["task_id"]
        status = mineru_state_path(config, task_id, self.url)
        status.parent.mkdir()
        digest = "a" * 64
        status.write_text(json.dumps({**original["mineru"], "probe": "passed", "reachable": True,
                                      "pdf_sha256": digest, "uploaded": True, "upload": "confirmed"}),
                          encoding="utf-8")
        upload_receipt_path(status, digest).write_text(json.dumps({"pdf_sha256": digest}), encoding="utf-8")

        updated = self.check_config(*save, "--no-render", "--mineru-url", self.url)
        self.assertEqual(updated["task_id"], task_id)
        self.assertTrue(updated["mineru"]["uploaded"])
        self.assertFalse(updated["mineru"]["enabled"])
        self.assertTrue(self.check_config("--use-config", config)["mineru"]["uploaded"])

        probe = {"ok": False, "attempted": True, "reachable": False, "error": "test service unavailable"}
        with mock.patch.object(check_env, "probe_mineru", return_value=probe):
            reprobed = self.check_config(*save, "--mineru-url", self.url, "--parser")
        self.assertEqual(reprobed["mineru"]["probe"], "failed")
        self.assertTrue(reprobed["mineru"]["uploaded"])
        self.assertEqual(self.check_config("--use-config", config)["mineru"], reprobed["mineru"])

        changed = self.check_config(*save, "--mineru", "--mineru-url", "http://other.example:8000")
        self.assertEqual(changed["task_id"], task_id)
        self.assertEqual(changed["mineru"]["probe"], "not_run")
        self.assertFalse(changed["mineru"]["uploaded"])

        restored = self.check_config(*save, "--mineru", "--mineru-url", self.url)
        self.assertEqual(restored["mineru"]["pdf_sha256"], digest)
        self.assertTrue(restored["mineru"]["uploaded"])
        separate = self.check_config("--save-config", self.root / "separate.json", "--python", sys.executable,
                                     "--mineru", "--mineru-url", self.url)
        self.assertNotEqual(separate["task_id"], task_id)
        self.assertFalse(separate["mineru"]["uploaded"])

    def test_legacy_path_only_record_is_unverified_after_resave(self):
        config = self.root / "task.json"
        save = ("--save-config", config, "--python", sys.executable, "--mineru", "--mineru-url", self.url)
        original = self.check_config(*save)
        legacy = config.with_name(f"{config.stem}.{original['task_id']}.mineru.json")
        legacy.write_text(json.dumps({**original["mineru"], "probe": "passed", "reachable": True,
                                      "uploaded": True, "upload": "confirmed"}), encoding="utf-8")
        updated = self.check_config(*save, "--no-render")
        self.assertEqual(updated["task_id"], original["task_id"])
        self.assertEqual(updated["mineru"]["probe"], "passed")
        self.assertEqual(updated["mineru"]["upload"], "unverified")
        self.assertFalse(updated["mineru"]["uploaded"])
        self.assertTrue(legacy.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
