import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import inject_toc
import verify_render


PAGE = """<!doctype html><html><head><style>body { margin: 0; }</style></head><body>
<div class="wrap">
<section id="overview"><h2 class="sec-title">Overview</h2></section>
<section class="panel" id="work"><h2 class='sec-title active'>Core work</h2></section>
<section id="flow"><h2 class="sec-title" id="flow-title">Workflow</h2>
<h3 class="sub">Background</h3><h3 class="sub">Methods</h3>
<h3 class="sub">Model</h3><h3 class="sub">Results</h3><h3 class="sub">Limits</h3>
<h3 class="subcaption">Unrelated heading</h3></section>
</div></body></html>"""


class TocModeTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.gettempdir()) / f"paper-reader-toc-{uuid.uuid4().hex}"
        root.mkdir()
        self.addCleanup(shutil.rmtree, root)
        self.html = root / "page.html"
        self.html.write_text(PAGE, encoding="utf-8")

    def inject(self, **options):
        with contextlib.redirect_stdout(io.StringIO()):
            return inject_toc.process(self.html, **options)

    def test_generation_and_l2_agree_on_both_modes(self):
        for compact, mode, entries in ((True, "h2-only", 3), (False, "full", 8)):
            with self.subTest(mode=mode):
                self.assertEqual(self.inject(h2_only=compact), 0)
                result = self.html.read_text(encoding="utf-8")
                self.assertIn(f'data-toc-mode="{mode}"', result)
                self.assertIn('<h3 class="sub"', result)
                self.assertEqual(inject_toc.inspect_toc(result), (mode, entries, entries, []))
                self.assertEqual(self.inject(h2_only=compact), 0)
                self.assertEqual(self.html.read_text(encoding="utf-8"), result)
                l2 = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS / "check_l2.py"), str(self.html)],
                    capture_output=True, text=True, encoding="utf-8",
                    env={**os.environ, "PYTHONUTF8": "1"}, check=False,
                )
                self.assertIn(f"21  PASS 目录模式、条目与锚点", l2.stdout)

    def test_legacy_full_and_wrong_compact_links(self):
        self.assertEqual(self.inject(), 0)
        full = self.html.read_text(encoding="utf-8").replace(' data-toc-mode="full"', "")
        self.assertEqual(inject_toc.inspect_toc(full), ("full", 8, 8, []))
        self.assertEqual(self.inject(h2_only=True), 0)
        compact = self.html.read_text(encoding="utf-8")
        duplicate_target = compact.replace('href="#work"', 'href="#overview"')
        duplicate_id = compact.replace('</body>', '<p id="work">duplicate</p></body>')
        for broken in (duplicate_target, duplicate_id, compact.replace('h2-only"', 'wrong"')):
            with self.subTest(broken=broken[:80]):
                self.assertTrue(inject_toc.inspect_toc(broken)[3])

    def test_incomplete_compact_mode_does_not_replace_file(self):
        original = PAGE.replace("sec-title active", "unrelated")
        self.html.write_text(original, encoding="utf-8")
        self.assertEqual(self.inject(h2_only=True), 2)
        self.assertEqual(self.html.read_text(encoding="utf-8"), original)


class RenderStatusTests(unittest.TestCase):
    class PlaywrightError(Exception):
        pass

    def render(self):
        return verify_render.verify("sample.html", [(1280, 900)])

    def test_missing_or_unlaunchable_browser_is_environment_unavailable(self):
        with mock.patch.object(verify_render, "_load_playwright", return_value=None):
            self.assertIsNone(self.render()[0])
        manager = mock.MagicMock()
        runtime = manager.__enter__.return_value
        runtime.chromium.launch.side_effect = self.PlaywrightError("cannot launch")
        with mock.patch.object(verify_render, "_load_playwright",
                               return_value=(lambda: manager, self.PlaywrightError)):
            results, error = self.render()
        self.assertIsNone(results)
        self.assertIn("cannot launch", error)

    def test_page_error_and_browser_disconnect_are_separate_outcomes(self):
        manager = mock.MagicMock()
        browser = manager.__enter__.return_value.chromium.launch.return_value
        browser.new_page.return_value.is_closed.return_value = False
        with (mock.patch.object(verify_render, "_load_playwright",
                                return_value=(lambda: manager, self.PlaywrightError)),
              mock.patch.object(verify_render, "_verify_viewport",
                                side_effect=self.PlaywrightError("page load failed"))):
            browser.is_connected.return_value = True
            results, error = self.render()
            self.assertIsNone(error)
            self.assertFalse(results[0]["ok"])
            self.assertIn("page load failed", results[0]["problems"][0])
            browser.is_connected.return_value = False
            results, error = self.render()
            self.assertIsNone(results)
            self.assertIn("浏览器连接中断", error)
