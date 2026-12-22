#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Paper-Reader claim -> evidence ledger checker.

Usage:
    python scripts/check_evidence.py <page.html> <paper_text.txt> <evidence.json>

The ledger is internal to the task and does not need to be shown in the page.
It records, for every claim that appears on the page, where the claim came from.
The page must carry the matching id on the element that contains the claim:

    <div class="conclusion" data-claim="C01">...</div>
    <div class="fig-explain" data-claim="C03 C04">...</div>

Checks performed:
  * evidence.json schema, unique claim ids, non-empty evidence lists
  * text evidence: each quote normalizes into the extracted source text
  * claim text: it must occur in an element carrying that data-claim after
    NFKC and whitespace-insensitive normalization (sub/sup are retained)
  * every data-claim id must resolve to a ledger claim
  * every supported conclusion container must carry at least one data-claim
  * all numeric values on the page (all forms, not only three decimals) must
    trace to the ledger, with each claim checked against its own evidence

Exit code 0 = all checks pass; 1 = at least one check failed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from decimal import Decimal
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path


SCHEMA = 1
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr", "path", "circle", "rect",
    "line", "polygon", "polyline", "use", "stop", "image",
}
SKIP_TAGS = {
    "head", "style", "script", "nav", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6", "sup", "sub",
}
# Claim text may contain <sub>/<sup> (chemical formulae, units). Those tags are
# kept for claim matching, but their contents are skipped when scanning page
# numbers so a subscript "4" in LiFePO4 does not look like a measured value.
CLAIM_SKIP_TAGS = SKIP_TAGS - {"sup", "sub"}
EVIDENCE_TYPES = {"text", "figure", "table", "metadata", "calculation"}
CLAIM_CONTAINER_CLASSES = frozenset({"conclusion", "fig-explain", "concl", "key-finding"})
CALCULATION_LABEL = "据原文数据计算"

# Deliberately broad: integers, decimals, thousands separators, percentages,
# unicode minus, and scientific notation. The preceding-character test below
# rejects digits that are part of an identifier such as LiFePO4, while unit
# suffixes (0.4C, 500ms, 85mAh) remain visible as numbers.
NUMBER_RE = re.compile(
    r"[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+\u2212]?\d+)?%?"
)
DATE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}"
    r"|\d{4}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}"
    r")(?!\d)"
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s<>\"']+")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
SECTION_RE = re.compile(
    r"(?:§|\b(?:Section|Sec\.?))\s*\d+(?:\.\d+)*\b", re.IGNORECASE
)
REF_RE = re.compile(
    r"\b(?:Fig(?:ure)?s?\.?|Table|Eq(?:uation)?s?\.?)\s*[A-Za-z]?\d+"
    r"(?:[a-z](?![A-Za-z]))?(?:\s*[–—-]\s*[A-Za-z]?\d+)?",
    re.IGNORECASE,
)
CN_REF_RE = re.compile(r"(?:图|表|式)\s*[A-Za-z]?\d+(?:[a-z])?(?:\s*[–—-]\s*[A-Za-z]?\d+)?")
CITATION_RE = re.compile(r"\[\d+(?:\s*[,;–—-]\s*\d+)*\]")
FIGURE_LOC_RE = re.compile(r"(?:Fig(?:ure)?s?\.?|图)\s*[A-Za-z]?\d+", re.IGNORECASE)
TABLE_LOC_RE = re.compile(r"(?:Table\s*[A-Za-z]?\d+|表\s*[A-Za-z]?\d+)", re.IGNORECASE)


def read_text(path):
    return Path(path).read_text(encoding="utf-8-sig", errors="replace")


def norm_text(text):
    """Normalise whitespace and PDF hyphenation without inventing characters."""
    text = text.replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\[[RW]\]\s*", "", text)
    # NFKC makes Å³ / Å<sup>3</sup> / LiFePO₄ comparable while preserving
    # ordinary words and punctuation for the verbatim claim check.
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_for_numbers(text):
    """Remove layout references/dates/identifiers before extracting numbers."""
    text = URL_RE.sub(" ", text)
    text = DOI_RE.sub(" ", text)
    text = DATE_RE.sub(" ", text)
    text = SECTION_RE.sub(" ", text)
    text = REF_RE.sub(" ", text)
    text = CN_REF_RE.sub(" ", text)
    text = CITATION_RE.sub(" ", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    return text.replace("\u2212", "-")


def normalize_number(token):
    token = token.replace("\u2212", "-").replace(",", "").lower()
    if token.startswith("+"):
        token = token[1:]
    return token


def numbers_in(text, *, clean=False):
    """Return all numeric tokens, optionally after layout-reference cleanup."""
    if clean:
        text = clean_for_numbers(text)
    out = []
    for m in NUMBER_RE.finditer(text):
        start = m.start()
        token = m.group(0)
        if start:
            prev = text[start - 1]
            # 2 in LiFePO4 / O2 is part of the identifier; 2.0 in 0.4C-2.0C
            # is a range endpoint because its token starts with a sign/dash.
            # Chinese prose can place a number directly after a character.
            if prev in "_." or (prev.isalnum() and not "\u3400" <= prev <= "\u9fff"):
                if token[0] not in "-+\u2212":
                    continue
        out.append(normalize_number(token))
    return out


class Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = attrs
        self.children = []


class DOM(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, dict(attrs)))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def classes(node):
    return set((node.attrs.get("class") or "").split())


def excluded(node, tags):
    return (node.tag in tags
            or bool(classes(node) & {"toc", "footer"})
            or "hidden" in node.attrs
            or node.attrs.get("aria-hidden") == "true")


def text_content(node):
    parts = []

    def walk(n):
        if excluded(n, CLAIM_SKIP_TAGS):
            return
        for child in n.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                walk(child)

    walk(node)
    return " ".join(parts)


def parse_page(path):
    parser = DOM()
    parser.feed(read_text(path))
    parser.close()

    visible = []
    claims = {}
    claim_containers = []
    scoped_text = {}

    def walk(node, skipped=False, ignored=False, scope=()):
        # data-evidence-ignore only hides generated copy from page-wide number
        # scanning. It must NOT hide a claim container or its claim from the
        # evidence check (that would let an author silently switch off the
        # required conclusion container coverage).
        structural = skipped or excluded(node, SKIP_TAGS)
        ignored = ignored or node.attrs.get("data-evidence-ignore") == "true"
        visible_skip = structural or ignored
        if not structural:
            ids = tuple((node.attrs.get("data-claim") or "").replace(",", " ").split())
            if ids:
                scope = ids
                body = norm_text(text_content(node))
                for cid in ids:
                    claims.setdefault(cid, []).append(body)
            if not ids and (container_classes := classes(node) & CLAIM_CONTAINER_CLASSES):
                claim_containers.append(sorted(container_classes))
        for child in node.children:
            if isinstance(child, str):
                if not visible_skip:
                    visible.append(child)
                if scope and not structural:
                    scoped_text.setdefault(scope, []).append(child)
            else:
                walk(child, structural, ignored, scope)

    walk(parser.root)
    return {
        "visible": " ".join(visible),
        "claims": claims,
        "claim_containers": claim_containers,
        "scoped_text": scoped_text,
    }


def clean_source(text):
    return norm_text(text)


def quote_in_source(quote, source):
    if not quote:
        return False
    start = r"(?<![\d+−-])(?<!\d[.,])" if quote[0].isdigit() else ""
    end = r"(?!\d|[.,]\d|\s*%)" if quote[-1].isdigit() else ""
    return re.search(start + re.escape(quote) + end, source) is not None


def calculation_number(value):
    token = norm_text(value) if isinstance(value, str) else ""
    if not NUMBER_RE.fullmatch(token):
        raise ValueError("expected a numeric string, optionally ending in %")
    token = normalize_number(token)
    number = Decimal(token.removesuffix("%"))
    if abs(number.as_tuple().exponent) > 1000:
        raise ValueError("numeric exponent is out of range")
    return token, Fraction(number)


def calculate(operation, values):
    if operation == "sum":
        return sum(values)
    if operation == "mean":
        return sum(values) / len(values)
    if operation not in ("difference", "ratio", "percentage", "percent_change"):
        raise ValueError("unsupported operation")
    if len(values) != 2:
        raise ValueError("%s requires exactly two inputs" % operation)
    first, second = values
    if operation == "difference":
        return first - second
    if not second:
        raise ValueError("denominator must be nonzero")
    if operation == "percent_change":
        return (first - second) / second * 100
    return first / second * (100 if operation == "percentage" else 1)


def calculation_result(evidence, source_numbers):
    for field in ("unit", "basis"):
        if not isinstance(evidence.get(field), str) or not evidence[field].strip():
            raise ValueError("%s is required" % field)
    inputs = evidence.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        raise ValueError("inputs must be a non-empty list")
    values = []
    input_units = set()
    for index, item in enumerate(inputs, 1):
        if not isinstance(item, dict) or type(item.get("evidence")) is not int:
            raise ValueError("input %d needs a 1-based evidence index" % index)
        token, value = calculation_number(item.get("value"))
        if token not in source_numbers.get(item["evidence"], ()):
            raise ValueError("input %d is absent from the referenced text/figure/table evidence" % index)
        values.append(value)
        input_units.add(token.endswith("%"))
    if len(input_units) != 1:
        raise ValueError("percent and non-percent inputs must use the same scale before calculation")
    percent_inputs = True in input_units
    operation = evidence.get("operation")
    expected = calculate(operation, values)
    token, actual = calculation_number(evidence.get("result"))
    unit = norm_text(evidence["unit"]).casefold()
    percent_unit = unit in {"%", "percent", "percentage", "百分比", "百分数"}
    point_unit = unit in {"pp", "p.p.", "percentage point", "percentage points", "百分点", "个百分点"}
    percent_result = operation in ("percentage", "percent_change") or (
        percent_inputs and operation in ("sum", "mean"))
    if percent_result and (not token.endswith("%") or not percent_unit):
        raise ValueError("percentage results require a % suffix and a percent unit")
    if not percent_result and (token.endswith("%") or percent_unit):
        raise ValueError("this operation does not produce a result with a percent unit or % suffix")
    if operation == "difference" and percent_inputs and not point_unit:
        raise ValueError("the difference between percentages must use percentage points")
    places = evidence.get("places")
    if places is not None:
        if type(places) is not int or not 0 <= places <= 12:
            raise ValueError("places must be an integer between 0 and 12")
        scale = 10 ** places
        scaled = abs(expected) * scale
        whole, remainder = divmod(scaled.numerator, scaled.denominator)
        rounded = Fraction(whole + (2 * remainder >= scaled.denominator), scale)
        expected = -rounded if expected < 0 else rounded
    if actual != expected:
        raise ValueError("result does not match the operation and rounding")
    return token


def validate(html_path, source_path, evidence_path, *, page_numbers=True):
    errors = []
    warnings = []
    try:
        page = parse_page(html_path)
    except Exception as exc:
        return {
            "ok": False,
            "errors": ["cannot parse HTML: %s" % exc],
            "warnings": [],
            "stats": {},
        }
    source = clean_source(read_text(source_path))
    try:
        ledger = json.loads(read_text(evidence_path))
    except Exception as exc:
        return {
            "ok": False,
            "errors": ["cannot load evidence JSON: %s" % exc],
            "warnings": [],
            "stats": {},
        }

    if not isinstance(ledger, dict):
        errors.append("evidence root must be a JSON object")
        ledger = {}
    if ledger.get("schema") != SCHEMA:
        errors.append("evidence.schema must be %d" % SCHEMA)
    claims = ledger.get("claims")
    if not isinstance(claims, list) or not claims:
        errors.append("evidence.claims must be a non-empty list")
        claims = []

    source_nums = set(numbers_in(source, clean=True))
    allowed_nums = set()
    seen_ids = set()
    numbers_by_claim = {}
    evidence_by_claim = {}
    evidence_count = 0
    declared_by_type = {typ: set() for typ in sorted(EVIDENCE_TYPES)}

    for i, claim in enumerate(claims, 1):
        where = "claims[%d]" % i
        if not isinstance(claim, dict):
            errors.append("%s must be an object" % where)
            continue
        cid = str(claim.get("id") or "").strip()
        if not cid:
            errors.append("%s.id is required" % where)
            continue
        if cid in seen_ids:
            errors.append("duplicate claim id: %s" % cid)
            continue
        seen_ids.add(cid)
        claim_text = str(claim.get("claim") or "").strip()
        if not claim_text:
            errors.append("%s.claim is empty" % cid)
        if not str(claim.get("section") or "").strip():
            errors.append("%s.section is required" % cid)
        evidence = claim.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append("%s.evidence must be a non-empty list" % cid)
            evidence = []
        claim_declared = set()
        calculation_sources = {}
        calculations = []

        for j, ev in enumerate(evidence, 1):
            ewhere = "%s.evidence[%d]" % (cid, j)
            if not isinstance(ev, dict):
                errors.append("%s must be an object" % ewhere)
                continue
            evidence_count += 1
            typ = str(ev.get("type") or "").strip().lower()
            if typ not in EVIDENCE_TYPES:
                errors.append("%s.type must be one of %s" % (ewhere, sorted(EVIDENCE_TYPES)))
                continue
            if typ == "calculation":
                calculations.append((ewhere, ev))
                continue
            previous_errors = len(errors)
            location = str(ev.get("location") or "").strip()
            if not location:
                errors.append("%s.location is required" % ewhere)
            if typ == "text":
                quote = str(ev.get("quote") or "").strip()
                normalized_quote = norm_text(quote)
                if not quote:
                    errors.append("%s text evidence needs quote" % ewhere)
                elif not quote_in_source(normalized_quote, source):
                    errors.append("%s quote not found in source text: %s" % (ewhere, quote[:90]))
            elif typ == "figure":
                if not FIGURE_LOC_RE.search(location):
                    errors.append("%s figure location must name a Fig./图 number" % ewhere)
                if not str(ev.get("observation") or "").strip():
                    errors.append("%s figure evidence needs observation" % ewhere)
            elif typ == "table":
                if not TABLE_LOC_RE.search(location):
                    errors.append("%s table location must name a Table/表 number" % ewhere)
                if not str(ev.get("observation") or "").strip():
                    errors.append("%s table evidence needs observation" % ewhere)
            else:  # metadata
                if not str(ev.get("source") or "").strip():
                    errors.append("%s metadata evidence needs source" % ewhere)
            declared = set()
            raw_nums = ev.get("numbers") or []
            if isinstance(raw_nums, str):
                raw_nums = [raw_nums]
            if not isinstance(raw_nums, list):
                errors.append("%s.numbers must be a list" % ewhere)
                raw_nums = []
            for val in raw_nums:
                found = numbers_in(norm_text(str(val)))
                if not found:
                    errors.append("%s.numbers entry has no number: %r" % (ewhere, val))
                declared.update(found)
            if typ == "text":
                quoted_nums = set(numbers_in(normalized_quote, clean=True))
                if extra := sorted(declared - quoted_nums):
                    errors.append("%s.numbers contains number(s) absent from its quote: %s"
                                  % (ewhere, ", ".join(extra)))
                declared = quoted_nums
            elif typ == "metadata" and ev.get("quote"):
                declared.update(numbers_in(str(ev.get("quote")), clean=True))
            if len(errors) != previous_errors:
                continue
            claim_declared.update(declared)
            declared_by_type[typ].update(declared)
            allowed_nums.update(declared)
            if typ in ("text", "figure", "table"):
                calculation_sources[j] = declared

        claim_nums = set(numbers_in(norm_text(claim_text), clean=True))
        cnorm = re.sub(r"\s+", "", norm_text(claim_text))
        for ewhere, ev in calculations:
            try:
                result = calculation_result(ev, calculation_sources)
                if result not in claim_nums:
                    raise ValueError("result must appear in the associated claim")
                if CALCULATION_LABEL not in cnorm:
                    raise ValueError("the associated claim must visibly label the result as “%s”" % CALCULATION_LABEL)
            except ValueError as exc:
                errors.append("%s calculation: %s" % (ewhere, exc))
                continue
            claim_declared.add(result)
            declared_by_type["calculation"].add(result)
            allowed_nums.add(result)
        numbers_by_claim[cid] = claim_nums
        evidence_by_claim[cid] = claim_declared
        missing_claim_nums = sorted(claim_nums - claim_declared)
        if missing_claim_nums:
            errors.append(
                "%s has number(s) with no text/figure/table/metadata/calculation source: %s"
                % (cid, ", ".join(missing_claim_nums))
            )

        refs = page["claims"].get(cid)
        if not refs:
            errors.append("%s is not present via data-claim on the page" % cid)
        else:
            if not any(cnorm and cnorm in re.sub(r"\s+", "", ref) for ref in refs):
                errors.append("%s claim text not found verbatim in its data-claim element" % cid)

    # Any data-claim id that is not in the ledger is a hard failure.
    for cid in sorted(page["claims"].keys() - seen_ids):
        errors.append("page data-claim %s has no ledger entry" % cid)

    if not page["claims"]:
        errors.append("page has no data-claim elements")
    for container_classes in page["claim_containers"]:
        errors.append(".%s has no data-claim" % "/.".join(container_classes))

    # Catch additional numbers in tagged text that were omitted from its
    # ledger sentence, without duplicating errors for numbers already checked.
    for scope, parts in page["scoped_text"].items():
        remaining = set(numbers_in(norm_text(" ".join(parts)), clean=True))
        for cid in scope:
            remaining.difference_update(numbers_by_claim.get(cid, ()), evidence_by_claim.get(cid, ()))
        if remaining:
            errors.append("data-claim %s has extra number(s) without evidence: %s"
                          % (" ".join(scope), ", ".join(sorted(remaining))))

    missing_page_nums = []
    if page_numbers:
        body = page["visible"]
        page_nums = set(numbers_in(norm_text(body), clean=True))
        missing_page_nums = sorted(page_nums - allowed_nums)
        if missing_page_nums:
            errors.append(
                "page number(s) with no source/ledger basis: %s"
                % ", ".join(missing_page_nums)
            )

    if ledger.get("paper") is not None and not isinstance(ledger.get("paper"), dict):
        errors.append("evidence.paper must be an object when present")

    stats = {
        "claims": len(seen_ids),
        "evidence": evidence_count,
        "page_claim_ids": len(page["claims"]),
        "source_numbers": len(source_nums),
        "declared_numbers": len(allowed_nums - source_nums),
        "visible_numbers": len(page_nums) if page_numbers else 0,
        "missing_page_numbers": missing_page_nums,
        "declared_by_type": {k: len(v) for k, v in declared_by_type.items()},
    }
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
        "claims": sorted(seen_ids),
    }


def print_result(result):
    print("=" * 78)
    print("Paper-Reader evidence ledger check")
    print("=" * 78)
    st = result.get("stats", {})
    print("claims: %s | evidence: %s | page claim ids: %s"
          % (st.get("claims", 0), st.get("evidence", 0), st.get("page_claim_ids", 0)))
    print("source numbers: %s | declared-only numbers: %s | page numbers: %s"
          % (st.get("source_numbers", 0), st.get("declared_numbers", 0),
             st.get("visible_numbers", 0)))
    if result.get("errors"):
        print("FAIL (%d)" % len(result["errors"]))
        for err in result["errors"][:80]:
            print("  - %s" % err)
        if len(result["errors"]) > 80:
            print("  ... and %d more" % (len(result["errors"]) - 80))
    else:
        print("PASS")
    print("-" * 78)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Check Paper-Reader claim -> evidence ledger and page numbers."
    )
    ap.add_argument("html", help="final HTML page")
    ap.add_argument("source", help="extracted full text (paper_text.txt)")
    ap.add_argument("evidence", help="evidence.json")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--no-page-numbers",
        action="store_true",
        help="only check claims/ledger, not every visible page number",
    )
    args = ap.parse_args(argv)
    result = validate(
        args.html, args.source, args.evidence,
        page_numbers=not args.no_page_numbers,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_result(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
