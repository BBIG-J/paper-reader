# -*- coding: utf-8 -*-
"""Extract text and tables from a PDF into a UTF-8 text file.
Usage: python extract_pdf_text.py <input.pdf> <output.txt>
"""
import pdfplumber
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

if len(sys.argv) < 3:
    print("Usage: python extract_pdf_text.py <input.pdf> <output.txt>")
    sys.exit(1)

pdf_path = sys.argv[1]
out_path = sys.argv[2]

all_text = []
with pdfplumber.open(pdf_path) as pdf:
    n = len(pdf.pages)
    all_text.append(f"=== TOTAL PAGES: {n} ===\n")
    for i, page in enumerate(pdf.pages):
        t = page.extract_text() or ""
        all_text.append(f"\n========== PAGE {i+1} ==========\n")
        all_text.append(t)
        try:
            tables = page.extract_tables()
            if tables:
                for ti, tb in enumerate(tables):
                    all_text.append(f"\n--- TABLE {ti+1} on page {i+1} ---\n")
                    for row in tb:
                        all_text.append(" | ".join("" if c is None else str(c) for c in row))
        except Exception as e:
            all_text.append(f"\n[table error: {e}]\n")

with open(out_path, "w", encoding="utf-8") as f:
    f.write("".join(all_text))

print(f"EXTRACTED to {out_path}")
print(f"CHARS: {sum(len(x) for x in all_text)}")
