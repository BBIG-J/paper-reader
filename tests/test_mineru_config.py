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
        args = mock.Mock(workspace=None, python=None, chrome=None, no_render=True, render=False,
                         temp_dir=None, output_dir=None, memory_dir=None, write_log=None,
                         mineru=False, mineru_url=None, parser=False)
        with (mock.patch.object(check_env, "probe_mineru") as probe,
              mock.patch.object(check_env, "read_workspace", return_value={"defaults": {}, "accepted": None}),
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
                   "config": {"PY": {"source": "当前解释器"}},
                   "status": {"required_ok": True}, "write_log": False,
                   "review": {"status": "summary"},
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
        test_dir = Path(tempfile.gettempdir()).resolve() / f"paper-reader-test-{uuid.uuid4().hex}"
        self.root = test_dir / "workspace"
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, test_dir)
        host_state = mock.patch.dict(os.environ, {"PAPER_READER_STATE_DIR": str(test_dir / "host-state")})
        host_state.start()
        self.addCleanup(host_state.stop)

    def run_mineru(self, pdf, status_path, probe_info, responses=()):
        env = {ENV_KEY: self.url, "PAPER_READER_MINERU_STATUS_FILE": str(status_path)}
        env["PAPER_READER_MINERU_APPROVAL"] = json.dumps({"url": self.url, "pdf": str(pdf.resolve()),
                                                        "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()})
        with (mock.patch.dict(os.environ, env),
              mock.patch.object(sys, "argv", ["mineru_parse.py", str(pdf), "--out", str(self.root)]),
              mock.patch.object(mineru, "probe", return_value=probe_info),
              mock.patch.object(mineru, "http", side_effect=responses) as http,
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            exit_code = mineru.main()
        return exit_code, http.call_args_list, json.loads(status_path.read_text(encoding="utf-8"))

    def check_config(self, *args, code=0):
        packages = {name: "test" for name in check_env.PACKAGE_NAMES}
        workspace = [] if "--use-config" in args else ["--workspace", str(self.root)]
        with (mock.patch.object(check_env, "probe_runtime",
                                side_effect=lambda py: ("3.13", packages) if py else (None, packages)) as probe,
              contextlib.redirect_stdout(io.StringIO()) as output,
              contextlib.redirect_stderr(io.StringIO()) as error):
            actual_code = check_env.main(["--json", *workspace, *map(str, args)])
            self.assertEqual(actual_code, code, error.getvalue())
        self.runtime_probe = probe
        return json.loads(output.getvalue()) if output.getvalue() else error.getvalue()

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

    def test_first_workspace_waits_then_subsequent_tasks_show_summary(self):
        config = self.root / "task.json"
        args = ("--save-config", config, "--python", sys.executable)
        preview = self.check_config(*args)
        self.assertEqual(preview["review"]["status"], "required")
        self.assertIn("first_run", preview["review"]["reasons"])
        self.assertFalse((self.root / ".paper-reader" / "workspace.json").exists())
        with mock.patch.object(check_env.subprocess, "run") as launch:
            blocked = self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", code=2)
        self.assertIn("待用户核对", blocked)
        launch.assert_not_called()

        modified = self.check_config(*args, "--output-dir", self.root / "my-output")
        self.assertEqual(modified["task_id"], preview["task_id"])
        self.assertEqual(modified["review"]["status"], "required")
        accepted = self.check_config("--use-config", config, "--review", "use")
        self.assertEqual(accepted["review"]["status"], "accepted")
        followup = self.root / "next.json"
        missing = self.check_config("--save-config", followup, "--python", sys.executable)
        self.assertEqual(missing["review"]["reasons"], ["output_dir_baseline_missing"])
        self.check_config("--use-config", followup, "--review", "use")
        later = self.check_config("--save-config", self.root / "later.json", "--python", sys.executable)
        self.assertEqual(later["review"]["status"], "summary")
        self.assertEqual(later["placeholders"]["OUTPUT_DIR"], str(self.root))

    def test_workspace_defaults_overrides_and_unexpected_drift(self):
        config = self.root / "task.json"
        base = self.root / "shared-output"
        self.check_config("--save-config", config, "--python", sys.executable, "--output-dir", base,
                          "--no-render", "--write-log", "--mineru-url", self.url)
        self.check_config("--use-config", config, "--review", "save")
        normal = self.check_config("--save-config", self.root / "next.json")
        self.assertEqual(normal["review"]["status"], "summary")
        self.assertEqual(normal["config"]["OUTPUT_DIR"]["source"], "工作区默认")
        self.assertEqual(normal["mineru"]["source"], "工作区默认")
        self.assertFalse(normal["mineru"]["enabled"])
        self.assertTrue(normal["write_log"])

        override = self.check_config("--save-config", self.root / "one-time.json", "--no-log",
                                     "--output-dir", self.root / "one-time-out")
        self.assertEqual(override["review"]["status"], "summary")
        self.assertFalse(override["write_log"])
        after = self.check_config("--save-config", self.root / "after.json")
        self.assertEqual(after["placeholders"]["OUTPUT_DIR"], str(base))
        self.assertTrue(after["write_log"])

        profile = self.root / ".paper-reader" / "workspace.json"
        data = json.loads(profile.read_text(encoding="utf-8"))
        data["defaults"]["output_dir"] = str(self.root / "changed-base")
        data["defaults"]["python"] = str(self.root / "missing-python")
        profile.write_text(json.dumps(data), encoding="utf-8")
        drift = self.check_config("--save-config", self.root / "drift.json")
        self.assertEqual(drift["review"]["status"], "required")
        self.assertIn("output_dir_changed", drift["review"]["reasons"])
        self.assertIn("python_fallback", drift["review"]["reasons"])

    def test_workspace_default_python_is_never_probed_before_host_confirmation(self):
        launcher = self.root / "workspace-python"
        launcher.write_bytes(b"interpreter fixture")
        profile = self.root / ".paper-reader" / "workspace.json"
        profile.parent.mkdir()
        profile.write_text(json.dumps({"schema": 1, "defaults": {"python": str(launcher)},
                                       "accepted": {"python": [str(launcher), "3.13"]}}), encoding="utf-8")
        config = self.root / "task.json"
        pending = self.check_config("--save-config", config, code=1)
        self.runtime_probe.assert_not_called()
        self.assertIsNone(pending["placeholders"]["PY"])
        self.assertEqual(pending["config"]["PY"]["requested"], str(launcher))
        self.assertIn("python_unconfirmed", pending["review"]["reasons"])
        self.assertNotIn("python_changed", pending["review"]["reasons"])
        self.assertNotIn("python_fallback", pending["review"]["reasons"])
        denied = self.check_config("--use-config", config, "--review", "use", code=2)
        self.assertIn("尚未确认", denied)
        confirmed = self.check_config("--use-config", config, "--approve-python")
        self.runtime_probe.assert_not_called()
        self.assertTrue(confirmed["refresh_required"])

        verified = self.check_config("--save-config", config)
        self.runtime_probe.assert_called_once_with(str(launcher))
        self.assertEqual(verified["task_id"], pending["task_id"])
        self.assertEqual(verified["placeholders"]["PY"], str(launcher))
        self.check_config("--use-config", config, "--review", "use")
        launcher.write_bytes(b"replacement interpreter fixture")
        with mock.patch.object(check_env.subprocess, "run") as launch:
            blocked = self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", code=2)
            launch.assert_not_called()
        self.assertIn("确认已失效", blocked)
        again = self.check_config("--save-config", config, code=1)
        self.runtime_probe.assert_not_called()
        self.assertIn("python_unconfirmed", again["review"]["reasons"])
        launcher.write_bytes(b"another revision after preview")
        stale = self.check_config("--use-config", config, "--approve-python", code=2)
        self.assertIn("自预检后已变化", stale)

    def test_first_task_overrides_do_not_hide_later_browser_changes(self):
        config = self.root / "task.json"
        browser = self.root / "browser"
        browser.write_bytes(b"browser fixture")
        with mock.patch.dict(os.environ, {"CHROME_PATH": str(browser)}):
            self.check_config("--save-config", config, "--no-render", "--output-dir", self.root / "one-time")
            self.check_config("--use-config", config, "--review", "use")
            baseline = self.check_config("--save-config", config)
            self.assertEqual(baseline["review"]["status"], "required")
            self.assertEqual(set(baseline["review"]["reasons"]),
                             {"chrome_baseline_missing", "output_dir_baseline_missing"})
            self.assertEqual(baseline["placeholders"]["OUTPUT_DIR"], str(self.root))
            self.check_config("--use-config", config, "--review", "use")
            self.assertEqual(self.check_config("--save-config", self.root / "next.json")["review"]["status"], "summary")
            replacement = self.root / "new-browser"
            replacement.write_bytes(b"another browser fixture")
            os.environ["CHROME_PATH"] = str(replacement)
            drift = self.check_config("--save-config", config)
            self.assertEqual(drift["review"]["reasons"], ["chrome_changed"])

    def test_mineru_requires_separate_authorization_and_checks_pdf_before_network(self):
        config = self.root / "task.json"
        pdf = self.root / "source.pdf"
        pdf.write_bytes(b"synthetic PDF revision A")
        save = ("--save-config", config, "--python", sys.executable, "--mineru", "--mineru-url", self.url)
        self.assertFalse(self.check_config(*save)["mineru"]["enabled"])
        denied = self.check_config("--use-config", config, "--approve-mineru", pdf, code=2)
        self.assertIn("待用户核对", denied)
        self.check_config("--use-config", config, "--review", "use")
        with mock.patch.object(check_env.subprocess, "run") as launch:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", "--probe", code=2)
        launch.assert_not_called()

        approved = self.check_config("--use-config", config, "--approve-mineru", pdf)
        self.assertTrue(approved["mineru"]["enabled"])
        pdf.write_bytes(b"synthetic PDF revision B")
        env = {ENV_KEY: self.url, "PAPER_READER_MINERU_STATUS_FILE": str(self.root / "status.json"),
               "PAPER_READER_MINERU_APPROVAL": json.dumps(approved["mineru"]["approval"])}
        with (mock.patch.dict(os.environ, env), mock.patch.object(mineru, "probe") as probe,
              mock.patch.object(sys, "argv", ["mineru_parse.py", str(pdf)]),
              contextlib.redirect_stderr(io.StringIO())):
            self.assertEqual(mineru.main(), 4)
        probe.assert_not_called()

        changed = self.check_config(*save, "--mineru-url", "http://other.example:8000")
        self.assertFalse(changed["mineru"]["enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
