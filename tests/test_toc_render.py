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
<h3 class="sub"><span class="num">3.1</span> Background</h3><h3 class="sub">3.2 Methods</h3>
<h3 class="sub">3.3 Model</h3><h3 class="sub">3.4 Results</h3><h3 class="sub">3.5 Limits</h3>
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

    def test_both_modes_preserve_the_complete_body_outline(self):
        for compact in (False, True):
            for invalid, message in (
                (PAGE.replace("sec-title active", "unrelated"), "three main headings"),
                (PAGE.replace('<h3 class="sub">3.5 Limits</h3>', ""), "five subsections"),
                (PAGE.replace("3.4 Results", "3.5 Results").replace("3.5 Limits", "3.4 Limits"),
                 "numbered 3.1 through 3.5 in order"),
                (PAGE.replace('<h3 class="sub">3.2 Methods</h3>', "")
                 .replace('<section class="panel" id="work">', '<h3 class="sub">3.2 Methods</h3>'
                          '<section class="panel" id="work">'),
                 "five subsections"),
                (PAGE.replace('<h3 class="sub">3.5 Limits</h3>', "")
                 .replace('</section>\n</div>', '</section><section><h3 class="sub">3.5 Limits</h3></section>\n</div>'),
                 "inside the third main section"),
            ):
                with self.subTest(compact=compact, message=message):
                    self.html.write_text(invalid, encoding="utf-8")
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        self.assertEqual(inject_toc.process(self.html, h2_only=compact), 2)
                    expected = "三大区目录需要恰好" if compact and message == "three main headings" else message
                    self.assertIn(expected, output.getvalue())
                    self.assertEqual(self.html.read_text(encoding="utf-8"), invalid)

    def test_standalone_third_title_band_supports_five_sibling_subsections(self):
        flat = PAGE.replace("Workflow</h2>", "Workflow</h2></section>").replace(
            '</h3><h3 class="subcaption">Unrelated heading</h3></section>',
            '</h3><h3 class="subcaption">Unrelated heading</h3>')
        for compact in (False, True):
            self.html.write_text(flat, encoding="utf-8")
            self.assertEqual(self.inject(h2_only=compact), 0)
            self.assertFalse(inject_toc.inspect_toc(self.html.read_text(encoding="utf-8"), required=True)[3])

    def test_static_and_rendered_checks_reject_incomplete_compact_body(self):
        self.assertEqual(self.inject(h2_only=True), 0)
        broken = self.html.read_text(encoding="utf-8").replace('<h3 class="sub">3.5 Limits</h3>', "")
        self.html.write_text(broken, encoding="utf-8")
        _, headings, links, problems = inject_toc.inspect_toc(broken, required=True)
        self.assertEqual((headings, links), (3, 3))
        self.assertIn("five subsections", problems[0])
        l2 = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "check_l2.py"), str(self.html)],
            capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"}, check=False,
        )
        self.assertIn("21  FAIL", l2.stdout)
        page = mock.Mock()
        page.content.return_value = broken
        page.evaluate.side_effect = lambda source: (
            {"tocExists": True, "tocFirstScreen": True, "pageOverflow": 0, "broken": [], "overflow": []}
            if source == verify_render.SNAPSHOT_JS else None
        )
        with (mock.patch.object(verify_render, "_wait_scroll_stable"),
              mock.patch.object(verify_render, "_check_anchor") as anchor):
            _, _, rendered_problems = verify_render._verify_viewport(
                page, self.html.as_uri(), 1280, 900, RuntimeError)
        self.assertEqual(problems, rendered_problems)
        anchor.assert_not_called()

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
