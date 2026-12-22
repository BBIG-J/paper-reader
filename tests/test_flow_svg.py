import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class FlowSvgTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"paper-reader-flow-{uuid.uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.html = self.root / "page.html"

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, "-B", str(script), *map(str, args)],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"}, check=False,
        )

    def generate_svg(self, linear=False):
        generator = SCRIPTS / "build_flow_svg.py"
        if linear:
            # Adapt a task-local copy using the same three sections as the skill workflow.
            source = generator.read_text(encoding="utf-8")
            start = source.index("FLOW_TITLE = ")
            end = source.index("# ---------------- 工具函数", start)
            source = source[:start] + """
FLOW_TITLE = "Linear experiment"
FLOW_DESCRIPTION = "Prepare, measure, and report."
STAGES = [dict(name="Measurement", band="blue", note="Report",
               nodes=[
                   dict(t="start", n="S", title="Prepare", sub="Sample"),
                   dict(t="step", n="①", title="Measure", sub="Record readings"),
                   dict(t="end", n="E", title="Report", sub="Publish result"),
               ])]
""" + source[end:]
            start = source.index("# ---------------- 示例反馈回路")
            end = source.index("# ---------------- 从实际绘图元素生成图例", start)
            generator = self.root / generator.name
            generator.write_text(source[:start] + source[end:], encoding="utf-8")
        svg_path = self.root / "flow.svg"
        result = self.run_script(generator, svg_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        return svg_path.read_text(encoding="utf-8")

    def check_svg(self, svg, steps):
        self.html.write_text(f"<html><body>{svg}</body></html>", encoding="utf-8")
        return self.run_script(SCRIPTS / "verify_svg.py", self.html, "--steps", steps)

    def check_l2_counts(self, status="PASS"):
        result = self.run_script(SCRIPTS / "check_l2.py", self.html)
        for row in range(1, 7):
            expected = status if row == 6 else "PASS"
            self.assertRegex(result.stdout, rf"(?m)^\s*{row}\s+{expected}\b")
        return result.stdout

    def check_shared_result(self, page, *, steps=3, failures=()):
        self.html.write_text(f"<html><body>{page}</body></html>", encoding="utf-8")
        svg = self.run_script(SCRIPTS / "verify_svg.py", self.html, "--steps", steps)
        l2 = self.run_script(SCRIPTS / "check_l2.py", self.html)
        self.assertEqual(svg.returncode, 1 if failures else 0, svg.stdout + svg.stderr)
        for row in (1, 2, 3, 4, 5, 6, 7, 8, 10):
            expected = "FAIL" if row in failures else "PASS"
            for result in (svg, l2):
                self.assertRegex(result.stdout, rf"(?m)^\s*{row}\s+{expected}\b")
        return svg.stdout, l2.stdout

    def test_linear_generator_and_both_validators(self):
        svg = self.generate_svg(linear=True)
        self.assertNotIn("<polygon", svg)
        self.assertNotIn('rx="8"', svg)
        self.assertNotIn("反馈回路</text>", svg)
        self.assertEqual(svg.count('marker-end="url(#'), 3)  # two links and one legend arrow
        self.assertNotIn("DLi", svg)
        result = self.check_svg(svg, 3)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        l2 = self.check_l2_counts()
        self.assertRegex(l2, r"(?m)^\s*20\s+PASS.*仅有主干箭头")

        # The visible step badge is a diagram label, not a result from the paper.
        claim = "The sample measured 2.5 mAh."
        source = self.root / "paper_text.txt"
        source.write_text(claim, encoding="utf-8")
        ledger = self.root / "evidence.json"
        ledger.write_text(json.dumps({"schema": 1, "claims": [{
            "id": "C01", "section": "3.4", "claim": claim,
            "evidence": [{"type": "text", "location": "Results", "quote": claim}],
        }]}), encoding="utf-8")
        self.html.write_text(f'{svg}<div class="conclusion" data-claim="C01">{claim}</div>', encoding="utf-8")
        result = self.run_script(SCRIPTS / "check_evidence.py", self.html, source, ledger)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        ledger.unlink()

        no_legend = re.sub(r'<g data-flow-legend=.*?</g>', '', svg, flags=re.S)
        result = self.check_svg(no_legend, 3)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.check_l2_counts()

    def test_linear_missing_link_and_wrong_sequence_count_fail(self):
        svg = self.generate_svg(linear=True)
        missing_link = re.sub(r'<line [^>]+/>', '', svg, count=1)
        result = self.check_svg(missing_link, 3)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("箭头数少于主干所需", result.stdout)
        self.check_l2_counts(status="FAIL")

        result = self.check_svg(svg, 4)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("--steps 4 与序列长度 3 不符", result.stdout)

    def test_branching_example_keeps_decisions_and_feedback_with_legacy_legend(self):
        svg = self.generate_svg()
        self.assertEqual(svg.count('stroke-width="1.4"'), 3)
        self.assertEqual(svg.count('marker-end="url(#aA)"'), 3)  # two loops and one legend arrow
        self.assertIn("三级安全等级", svg)
        for markup in (svg, svg.replace(' data-flow-legend="true"', '')):
            with self.subTest(legacy=markup != svg):
                result = self.check_svg(markup, 19)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("不含图例 2", result.stdout)
                self.check_l2_counts()

    def test_root_geometry_accepts_decimal_viewbox_and_excludes_marker_coordinates(self):
        svg = self.generate_svg(linear=True)
        svg = svg.replace('<svg class="svg-figure" viewBox="0 0 980 352"',
                          "<svg viewBox='-2.5 -2.0 987.0 359.0' class='svg-figure extra'", 1)
        svg = svg.replace('d="M2 1.2 L8.4 5 L2 8.8"', 'd="M2000 0 L4000 0"', 1)
        self.check_shared_result(svg)

        invalid = svg.replace("viewBox='-2.5 -2.0 987.0 359.0'", "viewBox='0 0 0 352'", 1)
        self.check_shared_result(invalid, failures=(8, 10))

    def test_invalid_coordinates_and_markers_fail_in_both_entry_points(self):
        svg = self.generate_svg(linear=True)
        for path in ('M1200,10 L1210,20', 'M2 10 L1200 20', 'M970 10 h20', 'M970 10 l20,5'):
            with self.subTest(path=path):
                page = svg.replace('</svg>', f'<path d="{path}" fill="none"/></svg>')
                self.check_shared_result(page, failures=(10,))
        bad_marker = svg.replace('marker-end="url(#aB)"', 'marker-end="url(#unknown)"', 1)
        self.check_shared_result(bad_marker, failures=(6,))

    def test_branch_groups_use_numeric_y_in_both_entry_points(self):
        svg = self.generate_svg()
        page, count = re.subn(r'<rect x="([^"]+)" y="(\d+)" width="([^"]+)" height="100" rx="8"',
                              r"<rect height='100' rx='8' x='\1' y='\2.0' width='\3'",
                              svg, count=1)
        self.assertEqual(count, 1)
        self.check_shared_result(page, steps=19)

    def test_explanations_and_other_sections_keep_their_lists(self):
        svg = self.generate_svg(linear=True)
        page = f"""<nav><ol><li>导航</li></ol></nav>
<h3>3.2 实验方法</h3><ol><li>Step 1: Collect test data</li></ol>
<h3>3.3 创新方法框架</h3>{svg}
<div class="contrib"><ol><li>减少人工依赖</li></ol></div>
<div class="two-col"><h4>为什么采用这一方案</h4>
<ul><li>降低读数偏差<ul><li>减少人工录入</li></ul></li></ul></div>
<section><h3>3.5 贡献与局限</h3><ul><li>缺少跨域实验</li></ul></section>"""
        results = self.check_shared_result(page)
        for output in results:
            self.assertIn("逐项检查 4 个列表", output)

    def test_all_method_lists_are_checked_even_with_an_earlier_explanation(self):
        svg = self.generate_svg(linear=True)
        explanation = '<div class="contrib"><h3>贡献</h3><ol><li>更容易复现</li></ol></div>'
        disguised = '<div class="contrib"><ul><li>Step 4: Fit the model</li></ul></div>'
        late = '<div class="card"><ol><li>补上未画出的流程</li></ol></div>'
        page = f'<h3>3.3 方法框架</h3>{svg}{explanation}<p>{"远" * 1500}</p>{disguised}{late}'
        results = self.check_shared_result(page, failures=(7,))
        for output in results:
            self.assertIn("列表 #2 <ul>", output)
            self.assertIn("列表 #3 <ol>", output)

    def test_procedure_cannot_pass_by_changing_list_tag_or_explainer_class(self):
        svg = self.generate_svg(linear=True)
        for procedure in (
            '<ul><li>补画缺失流程</li></ul>',
            '<dl><dt>步骤三</dt><dd>读出结果</dd></dl>',
            '<div role="list"><div role="listitem">步骤 3：读出结果</div></div>',
            '<div class="contrib"><ol><li>采集样本</li><li>训练模型</li></ol></div>',
            '<p>剩余步骤如下</p><div class="contrib"><ol><li>读出结果</li></ol></div>',
        ):
            with self.subTest(procedure=procedure):
                self.check_shared_result(f'<h3>3.3 创新框架</h3>{procedure}{svg}', failures=(7,))
