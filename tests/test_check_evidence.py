import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_evidence import CALCULATION_LABEL, CLAIM_CONTAINER_CLASSES, validate


class CalculationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"paper-reader-evidence-{uuid.uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.html = self.root / "page.html"
        self.source = self.root / "paper_text.txt"
        self.ledger = self.root / "evidence.json"
        self.source.write_text("The first group measured 1.80 mAh. Another group measured 5.3 mAh.",
                               encoding="utf-8")
        self.text_evidence = {"type": "text", "location": "Results, p. 5",
                              "quote": "The first group measured 1.80 mAh."}
        self.table_evidence = {"type": "table", "location": "Table 2, second row",
                               "observation": "The second group measured 2.5 mAh.", "numbers": ["2.5"]}
        self.calculation = {"type": "calculation", "operation": "mean",
                            "inputs": [{"value": "1.80", "evidence": 1}, {"value": "2.5", "evidence": 2}],
                            "result": "2.15", "unit": "mAh", "basis": "Equal weight per group"}

    def check(self, claim, evidence, *, html=None):
        if html is None:
            html = f'<div class="conclusion" data-claim="C01">{claim}</div>'
        self.html.write_text(html, encoding="utf-8")
        self.ledger.write_text(json.dumps({"schema": 1, "claims": [
            {"id": "C01", "section": "3.4", "claim": claim, "evidence": evidence}
        ]}), encoding="utf-8")
        return validate(self.html, self.source, self.ledger)

    def test_checked_table_number_remains_valid_without_text_match(self):
        result = self.check("Table 2 reports 2.5 mAh.", [self.table_evidence])
        self.assertTrue(result["ok"], result["errors"])

    def test_mean_recalculates_from_the_claims_checked_text_and_table(self):
        result = self.check(f"{CALCULATION_LABEL}，均值为2.15 mAh。",
                            [self.text_evidence, self.table_evidence, self.calculation])
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["stats"]["declared_by_type"]["calculation"], 1)

    def test_calculation_input_from_unrelated_text_is_rejected(self):
        calculation = {**self.calculation, "result": "3.9",
                       "inputs": [{"value": "5.3", "evidence": 1}, {"value": "2.5", "evidence": 2}]}
        result = self.check(f"{CALCULATION_LABEL}，均值为3.9 mAh。",
                            [self.text_evidence, self.table_evidence, calculation])
        self.assertFalse(result["ok"])
        self.assertIn("absent from the referenced", result["errors"][0])

    def test_wrong_result_and_undocumented_rounding_are_rejected(self):
        for value, places, valid in (("2.16", None, False), ("2.2", None, False), ("2.2", 1, True)):
            with self.subTest(value=value, places=places):
                result = self.check(f"{CALCULATION_LABEL}，均值为{value} mAh。", [
                    self.text_evidence, self.table_evidence, {**self.calculation, "result": value, "places": places}
                ])
                self.assertEqual(result["ok"], valid, result["errors"])
                if not valid:
                    self.assertIn("does not match the operation and rounding", result["errors"][0])

    def test_ratio_and_percentage_require_matching_units_and_result_scales(self):
        self.source.write_text("The first value was 4. The second was 2.", encoding="utf-8")
        ev = {"type": "text", "location": "Results", "quote": "The first value was 4. The second was 2."}
        inputs = [{"value": "4", "evidence": 1}, {"value": "2", "evidence": 1}]
        for operation, value, unit, valid in (
            ("ratio", "2", "无量纲", True),
            ("ratio", "2%", "%", False),
            ("ratio", "2", "%", False),
            ("percentage", "200%", "%", True),
            ("percentage", "2%", "%", False),
            ("percentage", "200%", "无量纲", False),
            ("percentage", "200", "%", False),
        ):
            with self.subTest(operation=operation, value=value, unit=unit):
                calculation = {"type": "calculation", "operation": operation, "inputs": inputs,
                               "result": value, "unit": unit, "basis": "The second value is the denominator"}
                result = self.check(f"{CALCULATION_LABEL}，结果为{value}。", [ev, calculation])
                self.assertEqual(result["ok"], valid, result["errors"])

    def test_percent_difference_is_in_points_and_percent_mean_stays_percent(self):
        quote = "The first group had 25%. The second group had 10%; absolute total 40."
        self.source.write_text(quote, encoding="utf-8")
        ev = {"type": "text", "location": "Results", "quote": quote}
        for operation, second, value, unit, valid in (
            ("difference", "10%", "15", "百分点", True),
            ("difference", "10%", "15%", "%", False),
            ("difference", "10%", "15", "无量纲", False),
            ("mean", "10%", "17.5%", "%", True),
            ("mean", "40", "32.5", "无量纲", False),
        ):
            with self.subTest(operation=operation, value=value, unit=unit):
                calculation = {"type": "calculation", "operation": operation,
                               "inputs": [{"value": "25%", "evidence": 1}, {"value": second, "evidence": 1}],
                               "result": value, "unit": unit, "basis": "Values from the same comparison"}
                result = self.check(f"{CALCULATION_LABEL}，结果为{value}。", [ev, calculation])
                self.assertEqual(result["ok"], valid, result["errors"])

    def test_relative_change_uses_the_second_input_as_baseline(self):
        calculation = {**self.calculation, "operation": "percent_change", "places": 1, "result": "-28.0%",
                       "unit": "%", "basis": "Second group as baseline"}
        result = self.check(f"{CALCULATION_LABEL}，相对变化为-28.0%。",
                            [self.text_evidence, self.table_evidence, calculation])
        self.assertTrue(result["ok"], result["errors"])

    def test_body_numbers_require_a_verified_quote_for_the_same_claim(self):
        result = self.check("第一组误差为1.80 mAh。", [self.text_evidence])
        self.assertTrue(result["ok"], result["errors"])
        result = self.check("第一组误差为5.3 mAh。", [self.text_evidence])
        self.assertFalse(result["ok"])
        self.assertTrue(any("C01 has number(s)" in error for error in result["errors"]))

    def test_text_numbers_cannot_override_the_quote(self):
        for value, valid in (("1.80", True), ("9", False)):
            with self.subTest(value=value):
                record = {**self.text_evidence, "numbers": [value]}
                result = self.check(f"第一组误差为{value} mAh。", [record])
                self.assertEqual(valid, result["ok"], result["errors"])
                if not valid:
                    self.assertIn("absent from its quote", result["errors"][0])

    def test_quote_cannot_start_inside_a_larger_number(self):
        quote = {**self.text_evidence, "quote": "80 mAh."}
        result = self.check("第一组误差为80 mAh。", [quote])
        self.assertFalse(result["ok"])
        self.assertIn("quote not found", result["errors"][0])

    def test_page_wide_number_check_uses_validated_ledger(self):
        claim = "第一组误差为1.80 mAh。"
        html = f'<div class="conclusion" data-claim="C01">{claim}</div><p>另有5.3 mAh。</p>'
        result = self.check(claim, [self.text_evidence], html=html)
        self.assertEqual(["5.3"], result["stats"]["missing_page_numbers"])

    def test_extra_number_inside_claim_needs_its_own_support(self):
        claim = "第一组误差为1.80 mAh。"
        html = f'<div class="conclusion" data-claim="C01">{claim}<span>另有2.5 mAh。</span></div>'
        result = self.check(claim, [self.text_evidence], html=html)
        self.assertTrue(any("extra number(s)" in error for error in result["errors"]))

    def test_calculation_label_must_be_in_the_visible_claim(self):
        details = "两组平均误差为2.15 mAh。"
        for claim, html in (
            (details, f'<p>{CALCULATION_LABEL}</p><p data-claim="C01">{details}</p>'),
            (f"{CALCULATION_LABEL}，{details}",
             f'<p data-claim="C01"><span hidden>{CALCULATION_LABEL}，</span>{details}</p>'),
        ):
            with self.subTest(claim=claim):
                result = self.check(claim, [self.text_evidence, self.table_evidence, self.calculation], html=html)
                self.assertFalse(result["ok"])
                self.assertTrue(any("visibly label" in error or "not found verbatim" in error
                                    for error in result["errors"]))

    def test_all_l2_conclusion_containers_require_claim_ids(self):
        claim = "第一组误差为1.80 mAh。"
        for cls in sorted(CLAIM_CONTAINER_CLASSES):
            with self.subTest(cls=cls):
                figure = f'<figure><img class="figure-img" src="figures/a.png"><p class="{cls}">结果</p></figure>'
                html = f'{figure}<div class="conclusion" data-claim="C01">{claim}</div>'
                result = self.check(claim, [self.text_evidence], html=html)
                self.assertIn(f".{cls} has no data-claim", result["errors"])
                if cls == "key-finding":
                    scripts = Path(__file__).resolve().parents[1] / "scripts"
                    l2 = subprocess.run(
                        [sys.executable, "-B", str(scripts / "check_l2.py"), str(self.html), str(self.source),
                         "--allow-no-evidence"],
                        capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"},
                        check=False,
                    )
                    self.assertIn("15  PASS", l2.stdout)
                    self.assertIn("23  FAIL", l2.stdout)
