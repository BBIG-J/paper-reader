"""
Fallback PDF text extractor using PyMuPDF (fitz) for papers with scrambled
double-column layout or when pdfplumber output is unreadable.

Usage:
    python extract_pdf_text_fitz.py <input.pdf> <output.txt>
"""
import sys
import fitz

def extract_text(pdf_path, output_path):
    doc = fitz.open(pdf_path)
    all_text = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text()
        all_text.append(f"\n--- Page {i} ---\n")
        all_text.append(text)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("".join(all_text))
    print(f"Extracted {len(doc)} pages to {output_path}")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python extract_pdf_text_fitz.py <input.pdf> <output.txt>")
        sys.exit(1)
    extract_text(sys.argv[1], sys.argv[2])
