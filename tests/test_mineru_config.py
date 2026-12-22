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
    import workspace_review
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
        patches = (
            mock.patch.object(workspace_review, "gettempdir", return_value=str(test_dir)),
            mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "test-session"}),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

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

    def form_config(self, config, *, mineru_choice="on", scope="session", action="use", endpoint=None, session_id=None):
        def submit(session, marker, **_):
            session.opened()
            proposal = session.submit("preview", {"workspace": action, "mineru": mineru_choice,
                                                    "scope": scope, "endpoint": endpoint or self.url,
                                                    "mineru_workspace_impact": "confirmed"})
            self.assertTrue(proposal["preview"])
            session.submit("confirm", {"preview": proposal["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            session_args = ("--session-id", session_id) if session_id else ()
            return self.check_config("--use-config", config, "--review-form", *session_args)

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
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", config, "--pdf", pdf, "--python", sys.executable, "--output-dir", base,
                          "--no-render", "--write-log")
        self.form_config(config, scope="workspace", action="save", mineru_choice="off")
        normal = self.check_config("--save-config", self.root / "next.json")
        self.assertEqual(normal["review"]["status"], "summary")
        self.assertEqual(normal["config"]["OUTPUT_DIR"]["source"], "工作区默认")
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
        denied = self.check_config("--use-config", config, "--approve-python", code=2)
        self.assertIn("本地浏览器表单", denied)
        self.runtime_probe.assert_not_called()
        pdf = self.root / "source.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", config, "--pdf", pdf, code=1)

        def submit(review, marker, **_):
            review.opened()
            review.submit("python", {"path": str(launcher)})
            proposal = review.submit("preview", {"workspace": "use", "mineru": "off", "scope": "session"})
            review.submit("confirm", {"preview": proposal["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            verified = self.check_config("--use-config", config, "--review-form")
        self.assertEqual(verified["task_id"], pending["task_id"])
        self.assertEqual(verified["placeholders"]["PY"], str(launcher))
        launcher.write_bytes(b"replacement interpreter fixture")
        with mock.patch.object(check_env.subprocess, "run") as launch:
            blocked = self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", code=2)
            launch.assert_not_called()
        self.assertIn("确认已失效", blocked)
        again = self.check_config("--save-config", config, code=1)
        self.runtime_probe.assert_not_called()
        self.assertIn("python_unconfirmed", again["review"]["reasons"])
        launcher.write_bytes(b"another revision after preview")
        def stale_submit(review, marker, **_):
            review.opened()
            review.submit("python", {"path": str(launcher)})

        with mock.patch.object(check_env, "serve_review", side_effect=stale_submit):
            stale = self.check_config("--use-config", config, "--review-form", code=2)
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
        preview = self.check_config("--save-config", first, "--pdf", papers[0], "--mineru",
                                    "--mineru-url", self.url)
        self.assertFalse(preview["mineru"]["enabled"])
        self.check_config("--use-config", first, "--confirm-mineru", "session", code=2)
        confirmed = self.form_config(first, scope="session")
        self.assertTrue(confirmed["mineru"]["enabled"])
        self.assertNotIn("approval", confirmed["mineru"])

        followup = self.check_config("--save-config", second, "--pdf", papers[1])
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

    def test_codex_thread_id_is_reused_across_paper_preflights(self):
        first_pdf = self.root / "first.pdf"
        second_pdf = self.root / "second.pdf"
        first_pdf.write_bytes(b"%PDF-first")
        second_pdf.write_bytes(b"%PDF-second")
        task = self.root / "first.json"
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-thread-one"}):
            preview = self.check_config("--save-config", task, "--pdf", first_pdf)
            self.assertEqual(preview["session_id"], "codex-thread-one")
            confirmed = self.form_config(task, scope="session")
            refreshed = self.check_config("--save-config", task)
            self.assertEqual(refreshed["session_id"], preview["session_id"])
            next_task = self.check_config("--save-config", self.root / "next.json", "--pdf", second_pdf)
            self.assertEqual(next_task["mineru"]["policy"], confirmed["mineru"]["policy"])
            self.assertFalse(next_task["mineru"]["review_required"])
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-thread-two"}):
            other_task = self.check_config("--save-config", self.root / "other.json", "--pdf", second_pdf)
            self.assertTrue(other_task["mineru"]["review_required"])

    def test_explicit_host_session_id_takes_precedence_over_codex_environment(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-thread"}):
            preview = self.check_config("--save-config", self.root / "paper.json", "--pdf", pdf,
                                        "--session-id", "host-session")
            editor = self.check_config("--save-config", self.root / "editor.json")
        self.assertEqual(preview["session_id"], "host-session")
        self.assertEqual(editor["session_id"], "codex-thread")

    def test_missing_host_session_id_limits_confirmation_to_task(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        task = self.root / "paper.json"

        def submit(review, marker, **_):
            review.opened()
            fields = {"workspace": "use", "mineru": "off"}
            with self.assertRaisesRegex(ValueError, "未取得宿主的稳定会话 ID"):
                review.submit("preview", {**fields, "scope": "session"})
            proposal = review.submit("preview", {**fields, "scope": "task"})
            review.submit("confirm", {"preview": proposal["preview"]})

        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": ""}):
            preview = self.check_config("--save-config", task, "--pdf", pdf)
            self.assertIsNone(preview["session_id"])
            with mock.patch.object(check_env, "serve_review", side_effect=submit):
                confirmed = self.check_config("--use-config", task, "--review-form")
            self.assertEqual(confirmed["mineru"]["policy"]["scope"], "task")
            following = self.check_config("--save-config", self.root / "next.json", "--pdf", pdf)
            self.assertTrue(following["mineru"]["review_required"])

    def test_project_settings_load_but_never_grant_new_session_permission(self):
        first = self.root / "first.json"
        later = self.root / "later.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", first, "--pdf", pdf, "--python", sys.executable)
        confirmed = self.form_config(first, scope="workspace", action="save")
        profile = self.root / ".paper-reader" / "workspace.json"
        values = json.loads(profile.read_bytes())["defaults"]
        self.assertTrue(values["mineru_enabled"])
        self.assertEqual(values["mineru_url"], self.url)
        self.assertEqual(confirmed["mineru"]["policy"]["scope"], "session")
        followup = self.check_config("--save-config", later, "--pdf", pdf)
        self.assertEqual(followup["mineru"]["policy"], confirmed["mineru"]["policy"])
        self.assertFalse(followup["python_confirmation_required"])

        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "another-chat", ENV_KEY: "http://env.example"}):
            new_session = self.check_config("--save-config", self.root / "new.json", "--pdf", pdf, code=1)
            self.runtime_probe.assert_not_called()
            self.assertTrue(new_session["python_confirmation_required"])
            self.assertTrue(new_session["mineru"]["requested"])
            self.assertFalse(new_session["mineru"]["enabled"])
            self.assertTrue(new_session["mineru"]["review_required"])
            self.assertEqual(new_session["mineru"]["source"], "工作区默认")
            self.assertEqual(new_session["mineru"]["url"], self.url)
            with mock.patch.object(check_env.subprocess, "run") as launch:
                failure = self.check_config("--use-config", first, "--run", "mineru_parse.py", pdf, code=2)
                launch.assert_not_called()
            self.assertIn("不属于当前会话", failure)

        changed = json.loads(profile.read_bytes())
        changed["defaults"]["mineru_url"] = "http://updated.example"
        profile.write_text(json.dumps(changed), encoding="utf-8")
        drift = self.check_config("--save-config", self.root / "drift.json", "--pdf", pdf)
        self.assertEqual(drift["mineru"]["url"], "http://updated.example")
        self.assertFalse(drift["mineru"]["enabled"])
        self.assertTrue(drift["mineru"]["review_required"])
        with mock.patch.object(check_env.subprocess, "run") as launch:
            failure = self.check_config("--use-config", first, "--run", "mineru_parse.py", pdf, code=2)
            launch.assert_not_called()
        self.assertIn("确认已变化", failure)

    def test_stale_form_cannot_replace_newer_scope_decision(self):
        first, second = (self.root / name for name in ("old.json", "new.json"))
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", first, "--pdf", pdf)
        stale = first.read_bytes()

        def overlap(session, marker, **_):
            session.opened()
            proposal = session.submit("preview", {"workspace": "use", "mineru": "on",
                                                   "endpoint": self.url, "scope": "session"})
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

    def test_interface_failure_requires_user_recovery_before_running(self):
        config = self.root / "task.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", config, "--pdf", pdf, "--mineru", "--mineru-url", self.url)
        self.form_config(config)
        payload, status = check_env.load_config(config)
        scope = payload["mineru"]["policy"]
        offline = {"ok": False, "configured": True, "attempted": True, "reachable": False,
                   "error": "health unavailable"}
        attempts = []
        for retry in (False, True):
            with self.subTest(retry=retry):
                code, calls, state = self.run_mineru(pdf, status, offline)
                self.assertEqual(code, 2)
                self.assertFalse(calls)
                attempts.append(state["attempt_id"])
                self.assertTrue(self.check_config("--use-config", config)["mineru"]["reconfigure_required"])
                with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
                    for script in ("extract_pdf_text_fitz.py", "mineru_parse.py"):
                        result = self.check_config("--use-config", config, "--run", script, pdf, code=2)
                        self.assertIn("--review-form", result)
                    launch.assert_not_called()
                if not retry:
                    confirmed = self.form_config(config, mineru_choice="retry", action="")
                    self.assertFalse(confirmed["mineru"]["reconfigure_required"])
                    with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
                        denied = self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py",
                                                   pdf, code=2)
                        self.assertIn("请先按表单已确认的选择重试 MinerU", denied)
                        launch.assert_not_called()
                        self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
                    launch.assert_called_once()
        self.assertNotEqual(*attempts)
        local = self.form_config(config, mineru_choice="local", action="")
        self.assertTrue(local["mineru"]["local_only"])
        self.assertFalse(local["mineru"]["enabled"])
        new_task = self.root / "next.json"
        later = self.check_config("--save-config", new_task, "--pdf", pdf)
        self.assertEqual(later["mineru"]["policy"], scope)
        with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
            self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", pdf)
        self.assertNotIn(ENV_KEY, launch.call_args.kwargs["env"])

    def test_switch_back_acknowledges_only_the_previewed_failure_for_that_endpoint(self):
        config = self.root / "task.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        other_url = "http://second.example:8000"
        self.check_config("--save-config", config, "--pdf", pdf)
        self.form_config(config)
        _, first_status = check_env.load_config(config)
        first_status.parent.mkdir()
        check_env.write_json(first_status, {"probe": "failed", "attempt_id": "first-a"})
        self.form_config(config, action="", endpoint=other_url)
        _, other_status = check_env.load_config(config)
        other_status.parent.mkdir()
        check_env.write_json(other_status, {"probe": "failed", "attempt_id": "first-b"})

        def switch_back(review, marker, **_):
            review.opened()
            fields = {"mineru": "on", "endpoint": self.url, "scope": "session"}
            old = review.submit("preview", fields)
            self.assertTrue(old["plan"]["mineru"]["previous_probe_failed"])
            check_env.write_json(first_status, {"probe": "failed", "attempt_id": "next-a"})
            with self.assertRaisesRegex(ValueError, "探活状态已变化"):
                review.submit("confirm", {"preview": old["preview"]})
            latest = review.submit("preview", fields)
            review.submit("confirm", {"preview": latest["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=switch_back):
            confirmed = self.check_config("--use-config", config, "--review-form")
        self.assertEqual(confirmed["mineru_retry"], {"url": self.url, "attempt_id": "next-a"})
        self.assertTrue(confirmed["mineru"]["retry_pending"])
        with mock.patch.object(check_env.subprocess, "run",
                               return_value=mock.Mock(returncode=0)) as launch:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
        self.assertEqual(launch.call_args.kwargs["env"][ENV_KEY], self.url)
        check_env.write_json(first_status, {"probe": "failed", "attempt_id": "new-failure"})
        self.assertTrue(self.check_config("--use-config", config)["mineru"]["reconfigure_required"])

    def test_automatic_render_selection_ignores_and_can_clear_pinned_browser(self):
        profile = self.root / ".paper-reader" / "workspace.json"
        profile.parent.mkdir()
        chosen = self.root / "pinned.exe"
        discovered = self.root / "discovered.exe"
        newer = self.root / "newer.exe"
        for browser in (chosen, discovered, newer):
            browser.touch()
        check_env.write_json(profile, {"schema": 1, "accepted": {},
                                      "defaults": {"chrome": str(chosen), "no_render": True}})
        editor = self.root / "editor.json"

        def submit(review, marker, **_):
            review.opened()
            proposal = review.submit("preview", {"render": "auto"})
            planned = proposal["plan"]
            self.assertEqual(planned["placeholders"]["CHROME"], str(discovered))
            self.assertEqual(planned["config"]["CHROME"]["source"], "test discovery")
            self.assertFalse(planned["render_disabled"])
            self.assertEqual(json.loads(profile.read_bytes())["defaults"]["chrome"], str(chosen))
            review.submit("confirm", {"preview": proposal["preview"]})

        with (mock.patch.dict(os.environ, {"CHROME_PATH": ""}),
              mock.patch.object(check_env, "discover_chromium",
                                return_value=(str(discovered), "test discovery")) as discover):
            once = self.check_config("--save-config", self.root / "once.json", "--render")
            self.assertEqual(once["placeholders"]["CHROME"], str(discovered))
            self.assertEqual(json.loads(profile.read_bytes())["defaults"]["chrome"], str(chosen))
            self.check_config("--save-config", editor)
            with mock.patch.object(check_env, "serve_review", side_effect=submit):
                self.check_config("--use-config", editor, "--edit-workspace-defaults")
            self.assertEqual(json.loads(profile.read_bytes())["defaults"], {"chrome": None, "no_render": False})
            discover.return_value = (str(newer), "test discovery")
            later = self.check_config("--save-config", self.root / "next.json")
            self.assertEqual(later["placeholders"]["CHROME"], str(newer))
            self.assertFalse(later["render_disabled"])

    def test_automatic_selection_can_be_saved_from_the_paper_form(self):
        profile = self.root / ".paper-reader" / "workspace.json"
        profile.parent.mkdir()
        pinned = self.root / "pinned.exe"
        auto = self.root / "automatic.exe"
        pinned.touch()
        auto.touch()
        check_env.write_json(profile, {"schema": 1, "accepted": {}, "defaults": {"chrome": str(pinned)}})
        config = self.root / "task.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")

        def submit(review, marker, **_):
            review.opened()
            fields = {"workspace": "save", "render": "auto", "mineru": "off", "scope": "session"}
            proposal = review.submit("preview", fields)
            self.assertEqual(proposal["plan"]["placeholders"]["CHROME"], str(auto))
            review.submit("confirm", {"preview": proposal["preview"]})

        with (mock.patch.dict(os.environ, {"CHROME_PATH": ""}),
              mock.patch.object(check_env, "discover_chromium", return_value=(str(auto), "test discovery")),
              mock.patch.object(check_env, "serve_review", side_effect=submit)):
            self.check_config("--save-config", config, "--pdf", pdf)
            self.check_config("--use-config", config, "--review-form")
        self.assertIsNone(json.loads(profile.read_bytes())["defaults"]["chrome"])

    def test_render_runner_enforces_confirmed_browser_and_setting(self):
        browser = self.root / "chosen-browser.exe"
        browser.touch()
        disabled = self.root / "disabled.json"
        self.check_config("--save-config", disabled, "--no-render")
        self.check_config("--use-config", disabled, "--review", "use")
        chosen = self.root / "chosen.json"
        self.check_config("--save-config", chosen, "--chrome", browser)
        confirmed = self.check_config("--use-config", chosen, "--review", "use")
        with (mock.patch.dict(os.environ, {"CHROME_PATH": "different-browser.exe"}),
              mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch):
            result = self.check_config("--use-config", disabled, "--run", "verify_render.py", "page.html", code=3)
            self.assertIn("已关闭渲染校验", result)
            result = self.check_config("--use-config", chosen, "--run", "verify_render.py", "page.html",
                                       "--chrome=other.exe", code=2)
            self.assertIn("浏览器由任务配置提供", result)
            result = self.check_config("--use-config", chosen, "--run", "verify_render.py", "page.html",
                                       "--viewports", "1280x900", code=2)
            self.assertIn("默认的三个视口", result)
            launch.assert_not_called()
            self.check_config("--use-config", chosen, "--run", "verify_render.py", "page.html")
            self.assertEqual(launch.call_args.args[0][0], confirmed["placeholders"]["PY"])
            self.assertEqual(launch.call_args.args[0][3:], ["--chrome", str(browser), "page.html"])
            self.assertEqual(launch.call_args.kwargs["env"]["CHROME_PATH"], str(browser))
            launch.reset_mock()
            browser.unlink()
            result = self.check_config("--use-config", chosen, "--run", "verify_render.py", "page.html", code=2)
            self.assertIn("浏览器已不存在", result)
            launch.assert_not_called()

    def test_unavailable_host_state_allows_browser_confirmed_local_parsing(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        file_instead_of_directory = self.root.parent / "state-file"
        file_instead_of_directory.write_text("not a directory", encoding="utf-8")
        for index, directory in enumerate((self.root, file_instead_of_directory)):
            with (self.subTest(directory=directory), mock.patch.dict(os.environ, {ENV_KEY: self.url}),
                  mock.patch.object(workspace_review, "gettempdir", return_value=str(directory))):
                config = self.root / f"task-{index}.json"
                initial = self.check_config("--save-config", config, "--pdf", pdf)
                self.assertTrue(initial["status"]["required_ok"])
                self.assertEqual(initial["session_storage"]["status"], "unavailable")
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
                self.assertIn("会话确认", summary)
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
            self.assertIn("无读取权限", blocked["session_storage"]["error"])
            local = self.form_config(config, mineru_choice="local")
        self.assertTrue(local["mineru"]["local_only"])
        self.assertFalse(local["mineru"]["enabled"])

    def test_unavailable_state_directory_keeps_workspace_python_approval_required(self):
        baseline = self.root / "baseline.json"
        self.check_config("--save-config", baseline, "--python", sys.executable)
        self.check_config("--use-config", baseline, "--review", "save")
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        with mock.patch.object(workspace_review, "gettempdir", return_value=str(self.root)):
            rejected = self.check_config("--save-config", self.root / "task.json", "--pdf", pdf, code=1)
        self.assertTrue(rejected["python_confirmation_required"])
        self.assertIsNone(rejected["placeholders"]["PY"])
        self.runtime_probe.assert_not_called()

    def test_legacy_host_directory_is_ignored(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        first = self.root / "first.json"
        legacy = self.root.parent / "legacy"
        legacy.mkdir()
        sentinel = legacy / "approval.json"
        sentinel.write_text('{"enabled": true}', encoding="utf-8")
        with mock.patch.dict(os.environ, {"PAPER_READER_STATE_DIR": str(legacy)}):
            preview = self.check_config("--save-config", first, "--pdf", pdf)
            self.assertFalse(preview["mineru"]["enabled"])
            self.assertEqual(preview["session_storage"]["status"], "ready")
            confirmed = self.form_config(first)
            self.assertTrue(confirmed["mineru"]["enabled"])
        self.assertEqual(list(legacy.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), '{"enabled": true}')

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
                         "--write-log", "确认范围 当前会话", "未探活", self.url,
                         plan["placeholders"]["TMP"]):
            self.assertIn(expected, summary)
        with mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch:
            self.check_config("--use-config", config, "--run", "mineru_parse.py", pdf)
        self.assertEqual(launch.call_args.args[0][0], plan["placeholders"]["PY"])
        env = launch.call_args.kwargs["env"]
        self.assertEqual(env["PAPER_READER_MEMORY_DIR"], str(memory))
        self.assertEqual(env["TMP"], plan["placeholders"]["TMP"])
        self.assertEqual(env[ENV_KEY], plan["mineru"]["url"])

    def test_delivery_and_log_configuration_keep_separate_paths_and_switch(self):
        config = self.root / "task.json"
        delivery = self.root / "custom" / "delivery"
        memory = self.root / "custom" / "logs"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", config, "--pdf", pdf, "--output-dir", delivery,
                          "--memory-dir", memory, "--no-log")
        self.form_config(config, mineru_choice="off")
        actual = self.check_config("--use-config", config)
        self.assertEqual(actual["placeholders"]["OUTPUT_DIR"], str(delivery))
        self.assertEqual(actual["placeholders"]["MEMORY_DIR"], str(memory))
        self.assertFalse(actual["write_log"])
        summary = self.check_config("--use-config", config, "--summary", text=True)
        self.assertIn(f"交付根目录  {delivery}", summary)
        self.assertIn(f"日志目录  {memory}  [--memory-dir · 关闭 · --no-log]", summary)
        with (mock.patch.dict(os.environ, {"PAPER_READER_MEMORY_DIR": str(self.root / "unconfirmed")}),
              mock.patch.object(check_env.subprocess, "run", return_value=mock.Mock(returncode=0)) as launch):
            self.check_config("--use-config", config, "--run", "extract_pdf_text_fitz.py", pdf)
        self.assertNotIn("PAPER_READER_MEMORY_DIR", launch.call_args.kwargs["env"])

    def test_edit_workspace_defaults_opens_when_summary_and_waits_for_latest_confirmation(self):
        initial = self.root / "initial.json"
        pdf = self.root / "initial.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", initial, "--pdf", pdf, "--python", sys.executable)
        first_confirmation = self.form_config(initial, action="save", mineru_choice="off")
        config = self.root / "editor.json"
        preview = self.check_config("--save-config", config)
        self.assertEqual(preview["review"]["status"], "summary")
        self.assertNotIn("pdf_input", preview)
        workspace_config = self.root / ".paper-reader" / "workspace.json"
        before = workspace_config.read_bytes()
        delivery = self.root / "delivery"
        logs = self.root / "my-logs"

        def submit(session, marker, **_):
            session.opened()
            self.assertTrue(session.plan["edit_workspace_defaults"])
            self.assertEqual(session.plan["placeholders"]["OUTPUT_DIR"], str(self.root))
            old = session.submit("preview", {"output_dir": str(self.root / "old")})
            edited = session.submit("preview", {"output_dir": str(delivery), "memory_dir": str(logs),
                                                "log": "on", "render": "off"})
            self.assertEqual(old["deadline"], edited["deadline"])
            self.assertEqual(workspace_config.read_bytes(), before)
            with self.assertRaisesRegex(ValueError, "最新预览"):
                session.submit("confirm", {"preview": old["preview"]})
            session.submit("confirm", {"preview": edited["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            self.check_config("--use-config", config, "--edit-workspace-defaults")
        after = self.check_config("--save-config", self.root / "next.json")
        self.assertEqual(after["review"]["status"], "summary")
        self.assertEqual(after["placeholders"]["OUTPUT_DIR"], str(delivery))
        self.assertEqual(after["placeholders"]["MEMORY_DIR"], str(logs))
        self.assertTrue(after["write_log"])
        self.assertTrue(after["render_disabled"])
        self.assertEqual(after["mineru"]["policy"], first_confirmation["mineru"]["policy"])

    def test_default_edit_only_persists_explicit_fields(self):
        browser = self.root / "discovered-browser.exe"
        browser.touch()
        initial = self.root / "initial.json"
        config = self.root / "editor.json"
        logs = self.root / "env-logs"
        workspace_config = self.root / ".paper-reader" / "workspace.json"

        def submit(session, marker, **_):
            session.opened()
            with self.assertRaisesRegex(ValueError, "至少修改一项"):
                session.submit("preview", {})
            proposal = session.submit("preview", {"log": "on"})
            session.submit("confirm", {"preview": proposal["preview"]})

        with mock.patch.dict(os.environ, {"CHROME_PATH": str(browser), "PAPER_READER_MEMORY_DIR": str(logs)}):
            self.check_config("--save-config", initial)
            self.check_config("--use-config", initial, "--review", "use")
            original = json.loads(workspace_config.read_bytes())
            self.check_config("--save-config", config)
            with mock.patch.object(check_env, "serve_review", side_effect=submit):
                self.check_config("--use-config", config, "--edit-workspace-defaults")
        saved = json.loads(workspace_config.read_bytes())
        self.assertEqual(saved["defaults"], {"write_log": True})
        self.assertEqual(saved["accepted"], {**original["accepted"], "log": [True, str(logs)]})
        following = self.check_config("--save-config", self.root / "following.json")
        self.assertNotEqual(following["config"]["MEMORY_DIR"]["source"], "工作区默认")

    def test_default_edit_requires_mineru_workspace_impact_in_latest_preview(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        initial = self.root / "initial.json"
        self.check_config("--save-config", initial, "--pdf", pdf)
        existing_workspace = self.form_config(initial)
        session = self.root / "session.json"
        self.check_config("--save-config", session, "--pdf", pdf, "--session-id", "existing", "--no-mineru")
        existing_session = self.form_config(session, mineru_choice="off", scope="session", session_id="existing")
        self.assertFalse(existing_session["mineru"]["enabled"])
        config = self.root / "editor.json"
        self.check_config("--save-config", config)
        endpoint = "http://replacement.example:9000"

        def submit(review, marker, **_):
            review.opened()
            with self.assertRaisesRegex(ValueError, "已有会话"):
                review.submit("preview", {"mineru": "off"})
            old = review.submit("preview", {"mineru": "off", "mineru_workspace_impact": "confirmed"})
            with self.assertRaisesRegex(ValueError, "已有会话"):
                review.submit("preview", {"mineru": "on", "endpoint": endpoint})
            with self.assertRaisesRegex(ValueError, "最新预览"):
                review.submit("confirm", {"preview": old["preview"]})
            before = self.check_config("--save-config", self.root / "before.json", "--session-id", "existing")
            self.assertEqual(before["mineru"]["policy"], existing_session["mineru"]["policy"])
            final = review.submit("preview", {"mineru": "on", "endpoint": endpoint,
                                              "mineru_workspace_impact": "confirmed"})
            review.submit("confirm", {"preview": final["preview"]})

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            self.check_config("--use-config", config, "--edit-workspace-defaults")
        after = self.check_config("--save-config", self.root / "after.json", "--pdf", pdf, "--session-id", "existing")
        self.assertTrue(after["mineru"]["review_required"])
        self.assertFalse(after["mineru"]["enabled"])
        self.assertNotEqual(after["mineru"].get("policy"), existing_workspace["mineru"]["policy"])
        self.assertEqual(after["mineru"]["url"], endpoint)
        self.assertEqual(after["mineru"]["upload"], "not_attempted")

    def test_default_edit_rolls_back_records_if_final_marker_cannot_be_saved(self):
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        initial = self.root / "initial.json"
        self.check_config("--save-config", initial, "--pdf", pdf, "--python", sys.executable)
        self.form_config(initial, action="save")
        config = self.root / "editor.json"
        first = self.check_config("--save-config", config)
        workspace_config = self.root / ".paper-reader" / "workspace.json"
        state = workspace_review.session_root(self.root)
        python_path = self.root / "other-python.exe"
        python_path.write_bytes(b"test interpreter identity")
        replace = os.replace

        def submit(session, marker, **_):
            session.opened()
            check_env.write_json(marker, {"status": "pending"})
            paths = [workspace_config, config, marker, *state.rglob("*.json")]
            before = {path: path.read_bytes() for path in paths}
            proposal = session.submit("preview", {"python": str(python_path), "log": "on", "mineru": "off",
                                                   "mineru_workspace_impact": "confirmed"})

            def fail_marker(source, target):
                if target == marker:
                    raise OSError("test marker write failure")
                replace(source, target)

            with mock.patch.object(os, "replace", side_effect=fail_marker):
                with self.assertRaisesRegex(OSError, "test marker"):
                    session.submit("confirm", {"preview": proposal["preview"]})
            self.assertEqual({path: path.read_bytes() for path in paths}, before)
            self.assertEqual(session.status, "pending")
            self.assertTrue(session.plan["edit_workspace_defaults"])
            session.submit("confirm", {"preview": proposal["preview"]})
            self.assertEqual(json.loads(marker.read_bytes())["status"], "confirmed")

        with mock.patch.object(check_env, "serve_review", side_effect=submit):
            self.check_config("--use-config", config, "--edit-workspace-defaults")
        later = self.check_config("--save-config", self.root / "later.json")
        self.assertTrue(later["write_log"])
        self.assertFalse(later["mineru"]["enabled"])
        self.assertEqual(later["placeholders"]["PY"], str(python_path))

    def test_pending_default_python_approval_is_not_written_before_editor_commits(self):
        initial = self.root / "initial.json"
        self.check_config("--save-config", initial, "--python", sys.executable)
        self.check_config("--use-config", initial, "--review", "save")
        state = workspace_review.session_root(self.root)
        before = {path: path.read_bytes() for path in state.rglob("*.json")}
        config = self.root / "editor.json"
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "new-editor"}):
            first = self.check_config("--save-config", config, code=1)
        self.assertTrue(first["python_confirmation_required"])

        def cancel(review, marker, **_):
            review.opened()
            candidate = review.plan["config"]["PY"]["requested"]
            preview = review.submit("python", {"path": candidate})
            self.assertFalse(preview["plan"]["python_confirmation_required"])
            self.assertEqual({path: path.read_bytes() for path in state.rglob("*.json")}, before)
            review.submit("cancel", {})
            raise ValueError(review.reason)

        with (mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "new-editor"}),
              mock.patch.object(check_env, "serve_review", side_effect=cancel)):
            self.check_config("--use-config", config, "--edit-workspace-defaults", code=2)
        self.assertEqual({path: path.read_bytes() for path in state.rglob("*.json")}, before)

    def test_cancelled_default_edit_leaves_workspace_and_mineru_unchanged(self):
        initial = self.root / "initial.json"
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-synthetic")
        self.check_config("--save-config", initial, "--pdf", pdf)
        confirmed = self.form_config(initial)
        config = self.root / "editor.json"
        self.check_config("--save-config", config)
        path = self.root / ".paper-reader" / "workspace.json"
        before = path.read_bytes()

        def cancel(session, marker, **_):
            session.opened()
            session.submit("preview", {"output_dir": str(self.root / "changed"), "mineru": "off",
                                       "mineru_workspace_impact": "confirmed"})
            session.submit("cancel", {})
            raise ValueError(session.reason)

        with mock.patch.object(check_env, "serve_review", side_effect=cancel):
            self.check_config("--use-config", config, "--edit-workspace-defaults", code=2)
        self.assertEqual(path.read_bytes(), before)
        following = self.check_config("--save-config", self.root / "following.json")
        self.assertEqual(following["mineru"]["policy"], confirmed["mineru"]["policy"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
