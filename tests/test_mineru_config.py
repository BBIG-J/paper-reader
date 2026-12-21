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
    from review_form import ReviewSession, review_marker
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
                         mineru=False, no_mineru=False, mineru_url=None, parser=False, session_id=None, state_dir=None)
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

    def check_config(self, *args, code=0, text=False):
        packages = {name: "test" for name in check_env.PACKAGE_NAMES}
        workspace = [] if "--use-config" in args else ["--workspace", str(self.root)]
        with (mock.patch.object(check_env, "probe_runtime",
                                side_effect=lambda py: ("3.13", packages) if py else (None, packages)) as probe,
              contextlib.redirect_stdout(io.StringIO()) as output,
              contextlib.redirect_stderr(io.StringIO()) as error):
            actual_code = check_env.main([*([] if text else ["--json"]), *workspace, *map(str, args)])
            self.assertEqual(actual_code, code, error.getvalue())
        self.runtime_probe = probe
        return (output.getvalue() if text else json.loads(output.getvalue())) if output.getvalue() else error.getvalue()

    def form_config(self, config, *, mineru_choice="on", scope="workspace", action="use", endpoint=None,
                    state_dir=None):
        def submit(session, marker, **_):
            session.opened()
            proposal = session.submit("preview", {"workspace": action, "mineru": mineru_choice,
                                                    "scope": scope, "endpoint": endpoint or self.url,
                                                    "state_dir": str(state_dir or "")})
            self.assertTrue(proposal["preview"])
            session.submit("confirm", {"preview": proposal["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            return self.check_config("--use-config", config, "--review-form")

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

    def test_mineru_confirmation_cannot_bypass_browser_form(self):
        config = self.root / "task.json"
        pdf = self.root / "source.pdf"
        pdf.write_bytes(b"synthetic PDF revision A")
        save = ("--save-config", config, "--pdf", pdf, "--mineru", "--mineru-url", self.url)
        self.assertFalse(self.check_config(*save)["mineru"]["enabled"])
        for flags in (("--approve-mineru", pdf), ("--confirm-mineru", "workspace"), ("--review", "use")):
            denied = self.check_config("--use-config", config, *flags, code=2)
            self.assertIn("--review-form", denied)
        with mock.patch.object(check_env.subprocess, "run") as launch:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", "--probe", code=2)
        launch.assert_not_called()
        marker = review_marker(config, json.loads(config.read_text(encoding="utf-8"))["task_id"])
        marker.write_text('{"status":"pending"}', encoding="utf-8")
        blocked = self.check_config("--use-config", config, "--review-form", code=2)
        self.assertIn("新的任务配置文件", blocked)
        self.check_config(*save, code=2)

    def test_form_rejects_partial_stale_and_late_submissions(self):
        clock = mock.Mock(return_value=0)
        plan = {"python_confirmation_required": False, "status": {"required_ok": True}}
        finish = mock.Mock()
        form = ReviewSession(plan, lambda fields: (plan, fields), mock.Mock(), finish, clock=clock)
        with self.assertRaisesRegex(ValueError, "尚未打开"):
            form.submit("preview", {})
        form.opened()
        with self.assertRaisesRegex(ValueError, "最新预览"):
            form.submit("confirm", {})
        first = form.submit("preview", {"choice": "on"})
        latest = form.submit("preview", {"choice": "off"})
        self.assertEqual(first["deadline"], latest["deadline"])
        with self.assertRaisesRegex(ValueError, "最新预览"):
            form.submit("confirm", {"preview": first["preview"]})
        # Browser remains active up to the absolute deadline.
        for seconds in range(60, 1800, 60):
            clock.return_value = seconds
            form.submit("heartbeat", {})
        clock.return_value = 1800
        with self.assertRaisesRegex(ValueError, "超时"):
            form.submit("confirm", {"preview": latest["preview"]})
        self.assertEqual(form.status, "terminated")
        finish.assert_not_called()

    def test_session_choice_applies_to_new_pdfs_without_separate_confirmation(self):
        first = self.root / "first.json"
        second = self.root / "second.json"
        papers = [self.root / f"paper-{index}.pdf" for index in range(2)]
        for index, pdf in enumerate(papers):
            pdf.write_bytes(f"%PDF-1.7\nSynthetic source {index}\n".encode())
        session = ("--session-id", "chat-one")
        preview = self.check_config("--save-config", first, "--pdf", papers[0], *session, "--mineru",
                                    "--mineru-url", self.url)
        self.assertFalse(preview["mineru"]["enabled"])
        self.check_config("--use-config", first, "--confirm-mineru", "session", code=2)
        confirmed = self.form_config(first, scope="session")
        self.assertTrue(confirmed["mineru"]["enabled"])
        self.assertNotIn("approval", confirmed["mineru"])

        followup = self.check_config("--save-config", second, "--pdf", papers[1], *session)
        self.assertEqual(followup["review"]["status"], "summary")
        self.assertFalse(followup["mineru"]["review_required"])
        self.assertEqual(followup["mineru"]["source"], "会话已确认")
        self.assertFalse(followup["mineru"]["uploaded"])
        separate = self.check_config("--save-config", self.root / "other.json", "--session-id", "chat-two")
        self.assertFalse(separate["mineru"]["enabled"])
        self.assertTrue(separate["mineru"]["review_required"])

        for index, config in enumerate((first, second)):
            pdf = papers[index]
            content = pdf.read_bytes()
            ready = {"ok": True, "configured": True, "attempted": True, "reachable": True}
            created = b'{"task_id":"task","files":[{"file_id":"file","upload":{"url":"/upload"}}]}'
            with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
                self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
            self.assertEqual(json.loads(run.call_args.kwargs["env"]["PAPER_READER_MINERU_APPROVAL"]),
                             {"url": self.url, "scope": "session", "pdf": str(pdf),
                              "sha256": hashlib.sha256(content).hexdigest()})
            with (mock.patch.dict(os.environ, run.call_args.kwargs["env"]),
                  mock.patch.object(sys, "argv", ["mineru_parse.py", str(pdf), "--out", str(self.root)]),
                  mock.patch.object(mineru, "probe", return_value=ready),
                  mock.patch.object(mineru, "http", side_effect=[(202, created), (204, b""), (500, b"")]) as http,
                  contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(mineru.main(), 3)
            self.assertEqual(http.call_args_list[1].args[2], content)
            observed = self.check_config("--use-config", config)["mineru"]
            self.assertTrue(observed["uploaded"])
            self.assertEqual(observed["pdf_sha256"], hashlib.sha256(content).hexdigest())

    def test_workspace_choice_pins_address_and_changed_choice_invalidates_old_tasks(self):
        first = self.root / "first.json"
        later = self.root / "later.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", first, "--pdf", pdf, "--mineru", "--mineru-url", self.url)
        self.form_config(first)

        other_url = "http://other.example:8000"
        with mock.patch.dict(os.environ, {ENV_KEY: other_url}):
            inherited = self.check_config("--save-config", later, "--session-id", "another-chat", "--pdf", pdf)
        self.assertTrue(inherited["mineru"]["enabled"])
        self.assertEqual(inherited["mineru"]["url"], self.url)
        self.assertEqual(inherited["mineru"]["source"], "工作区已确认")

        changed = self.check_config("--save-config", later, "--session-id", "another-chat",
                                    "--mineru", "--mineru-url", other_url)
        self.assertTrue(changed["mineru"]["review_required"])
        self.assertFalse(changed["mineru"]["enabled"])
        with mock.patch.object(check_env.subprocess, "run") as launch:
            self.check_config("--use-config", later, "--run", "mineru_parse.py", "--probe", code=2)
        launch.assert_not_called()
        self.form_config(later, action="", endpoint=other_url)
        with mock.patch.object(check_env.subprocess, "run") as launch:
            stale = self.check_config("--use-config", first, "--run", "mineru_parse.py", "--probe", code=2)
        launch.assert_not_called()
        self.assertIn("确认已变化", stale)

        self.check_config("--save-config", later, "--session-id", "another-chat", "--no-mineru")
        self.form_config(later, action="", mineru_choice="off")
        with mock.patch.dict(os.environ, {ENV_KEY: self.url}):
            disabled = self.check_config("--save-config", self.root / "disabled.json")
        self.assertFalse(disabled["mineru"]["enabled"])
        self.assertFalse(disabled["mineru"]["review_required"])

    def test_stale_form_cannot_replace_newer_scope_decision(self):
        first, second = (self.root / name for name in ("old.json", "new.json"))
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", first, "--pdf", pdf)
        stale = first.read_bytes()

        def overlap(session, marker, **_):
            session.opened()
            proposal = session.submit("preview", {"workspace": "use", "mineru": "on",
                                                   "endpoint": self.url, "scope": "workspace"})
            self.check_config("--save-config", second, "--pdf", pdf)
            self.form_config(second, mineru_choice="off")
            with self.assertRaisesRegex(ValueError, "设置在表单打开后已更新"):
                session.submit("confirm", {"preview": proposal["preview"]})
            self.assertEqual(session.status, "terminated")
            raise ValueError("stale preview rejected")

        with mock.patch.object(check_env, "serve_review", side_effect=overlap):
            self.check_config("--use-config", first, "--review-form", code=2)
        self.assertEqual(first.read_bytes(), stale)
        after = self.check_config("--save-config", self.root / "after.json", "--pdf", pdf)
        self.assertFalse(after["mineru"]["enabled"])
        self.assertFalse(after["mineru"]["review_required"])

    def test_scope_does_not_upload_a_different_or_changed_task_pdf(self):
        config = self.root / "task.json"
        pdf = self.root / "paper.pdf"
        other = self.root / "other.pdf"
        pdf.write_bytes(b"%PDF-original")
        other.write_bytes(pdf.read_bytes())
        self.check_config("--save-config", config, "--pdf", pdf)
        self.form_config(config)
        with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
        self.check_config("--save-config", config, "--pdf", other, code=2)
        pdf.write_bytes(b"%PDF-changed")
        self.check_config("--save-config", config, "--pdf", pdf, code=2)
        env = run.call_args.kwargs["env"]
        for candidate in (other, pdf):
            with (self.subTest(candidate=candidate), mock.patch.dict(os.environ, env),
                  mock.patch.object(sys, "argv", ["mineru_parse.py", str(candidate)]),
                  mock.patch.object(mineru, "probe") as probe,
                  contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(mineru.main(), 4)
            probe.assert_not_called()

    def test_interface_unavailable_requests_reconfiguration_with_no_pdf_upload(self):
        config = self.root / "task.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", config, "--pdf", pdf, "--mineru", "--mineru-url", self.url)
        self.form_config(config)
        with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
        env = run.call_args.kwargs["env"]
        ready = {"ok": True, "configured": True, "attempted": True, "reachable": True}
        offline = {**ready, "ok": False, "error": "health unavailable"}
        for health, calls in ((offline, 0), (ready, 1)):
            with (self.subTest(health=health),
                  mock.patch.dict(os.environ, env),
                  mock.patch.object(sys, "argv", ["mineru_parse.py", str(pdf), "--out", str(self.root)]),
                  mock.patch.object(mineru, "probe", return_value=health),
                  mock.patch.object(mineru, "http", return_value=(503, b"")) as http,
                  contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(mineru.main(), 2)
                self.assertEqual(http.call_count, calls)
            observed = self.check_config("--use-config", config)["mineru"]
            self.assertTrue(observed["reconfigure_required"])
            self.assertFalse(observed["uploaded"])

    def test_unavailable_host_state_allows_browser_confirmed_local_parsing(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        file_instead_of_directory = self.root.parent / "state-file"
        file_instead_of_directory.write_text("not a directory", encoding="utf-8")
        for index, directory in enumerate((self.root / "state", "relative-state", file_instead_of_directory)):
            with self.subTest(directory=directory), mock.patch.dict(os.environ, {ENV_KEY: self.url}):
                config = self.root / f"task-{index}.json"
                initial = self.check_config("--save-config", config, "--pdf", pdf, "--state-dir", directory)
                self.assertTrue(initial["status"]["required_ok"])
                self.assertEqual(initial["state_directory"]["status"], "unavailable")
                self.assertEqual(initial["mineru"]["policy_status"], "unavailable")
                self.assertFalse(initial["mineru"]["enabled"])
                self.check_config("--use-config", config, "--summary", code=2, text=True)
                with mock.patch.object(check_env.subprocess, "run") as launch:
                    self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", code=2)
                launch.assert_not_called()
                local = self.form_config(config, mineru_choice="local",
                                         action="use" if initial["review"]["status"] == "required" else "")
                self.assertTrue(local["mineru"]["local_only"])
                self.assertFalse(local["mineru"]["review_required"])
                summary = self.check_config("--use-config", config, "--summary", text=True)
                self.assertIn("本次仅本地解析", summary)
                self.assertIn("无法读取确认", summary)
                with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
                    self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", pdf)
                    self.assertNotIn(ENV_KEY, launch.call_args.kwargs["env"])
                    launch.reset_mock()
                    denied = self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf, code=2)
                    self.assertIn("未启用", denied)
                    launch.assert_not_called()
        self.assertFalse((self.root / "state").exists())

    def test_permission_error_is_different_from_no_mineru_confirmation(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        missing = self.check_config("--save-config", self.root / "normal.json", "--pdf", pdf)
        self.assertEqual(missing["mineru"]["policy_status"], "unconfirmed")
        config = self.root / "unreadable.json"
        with mock.patch.object(check_env, "mineru_context", side_effect=PermissionError("无读取权限")):
            blocked = self.check_config("--save-config", config, "--pdf", pdf)
            self.assertEqual(blocked["mineru"]["policy_status"], "unavailable")
            self.assertIn("无读取权限", blocked["state_directory"]["error"])
            local = self.form_config(config, mineru_choice="local")
        self.assertTrue(local["mineru"]["local_only"])
        self.assertFalse(local["mineru"]["enabled"])

    def test_unavailable_state_directory_keeps_workspace_python_approval_required(self):
        baseline = self.root / "baseline.json"
        self.check_config("--save-config", baseline, "--python", sys.executable)
        self.check_config("--use-config", baseline, "--review", "save")
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        rejected = self.check_config("--save-config", self.root / "task.json", "--pdf", pdf,
                                     "--state-dir", "relative", code=1)
        self.assertTrue(rejected["python_confirmation_required"])
        self.assertIsNone(rejected["placeholders"]["PY"])
        self.runtime_probe.assert_not_called()

    def test_browser_corrects_state_directory_and_reuses_confirmation(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        first = self.root / "first.json"
        self.check_config("--save-config", first, "--pdf", pdf)
        confirmed = self.form_config(first)
        next_config = self.root / "next.json"
        with mock.patch.dict(os.environ, {"PAPER_READER_STATE_DIR": "invalid-relative"}):
            status = self.check_config("--save-config", next_config, "--pdf", pdf)
            self.assertFalse(status["mineru"]["enabled"])
            fixed = self.form_config(next_config, mineru_choice="reuse", action="",
                                     state_dir=confirmed["state_directory"]["path"])
            self.assertEqual(fixed["state_directory"]["source"], "本次指定")
            self.assertEqual(fixed["mineru"]["policy"], confirmed["mineru"]["policy"])
            summary = self.check_config("--use-config", next_config, "--summary", text=True)
            self.assertIn("启用，" + self.url, summary)
            self.assertIn("确认范围 当前工作区", summary)
            with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
                self.check_config("--use-config", next_config, "--run", "mineru_parse.py", pdf)
                self.assertEqual(launch.call_args.kwargs["env"][ENV_KEY], self.url)

    def test_summary_matches_final_runner_configuration(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        config = self.root / "task.json"
        result_dir = self.root / "delivery"
        memory = self.root / "logs"
        self.check_config("--save-config", config, "--pdf", pdf, "--no-render", "--write-log",
                          "--output-dir", result_dir, "--memory-dir", memory)
        plan = self.form_config(config)
        summary = self.check_config("--use-config", config, "--summary", text=True)
        for expected in (str(pdf), sys.executable, "版本 3.13", "--no-render", str(result_dir), str(memory),
                         "--write-log", "宿主状态目录", "确认范围 当前工作区", "未探活", self.url,
                         plan["placeholders"]["TMP"]):
            self.assertIn(expected, summary)
        with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
        self.assertEqual(launch.call_args.args[0][0], plan["placeholders"]["PY"])
        env = launch.call_args.kwargs["env"]
        self.assertEqual(env["PAPER_READER_MEMORY_DIR"], str(memory))
        self.assertEqual(env["TMP"], plan["placeholders"]["TMP"])
        self.assertEqual(env[ENV_KEY], plan["mineru"]["url"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
