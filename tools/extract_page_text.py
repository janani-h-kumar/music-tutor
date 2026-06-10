"""
tools/extract_page_text.py
--------------------------
Atomic tool: extracts clean markdown text from a single PDF page.

Returns both the text content and a quality flag so the ingestion
pipeline knows whether to rely on MXL abstract or page image instead.

Text quality levels
-------------------
  "rich"   — plenty of prose; text layer is the primary teaching content
  "sparse" — mostly diagrams/notation; text layer is thin but present
  "empty"  — no usable text; the page is notation-only or a full image

Known sparse/empty pages in trinity_grade3_theory.pdf (1-indexed PDF pages):
  7,8,9,10,11,12,16,17,21,23,24,25,27,29,30,31,33,34,35,36,39,40,41,43,44,45,
  57,58,59,60  — these pages still get ingested; content comes from MXL abstract
                  or the PNG fallback in the UI.
"""

from __future__ import annotations

import re
from pathlib import Path

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None


# Pages (1-indexed PDF page numbers) that are predominantly musical notation.
# PyMuPDF extracts very little from these; flag them so the pipeline can
# use MXL abstract + PNG instead.
_SPARSE_PAGES: set[int] = {
    7, 8, 9, 10, 11, 12, 16, 17, 21, 23, 24, 25, 27,
    29, 30, 31, 33, 34, 35, 36, 39, 40, 41, 43, 44, 45,
    57, 58, 59, 60,
}

_SPARSE_WORD_THRESHOLD = 60   # fewer words → "sparse"
_EMPTY_WORD_THRESHOLD  = 10   # fewer words → "empty"


def extract_page_text(
    pdf_path: str | Path,
    pdf_page_num: int,          # 1-indexed
) -> dict:
    """
    Extract text from one PDF page.

    Parameters
    ----------
    pdf_path     : path to the source PDF
    pdf_page_num : 1-based page number inside the PDF

    Returns
    -------
    {
      "pdf_page_num"  : int,
      "markdown"      : str,   # cleaned text, may be empty string
      "text_quality"  : "rich" | "sparse" | "empty",
      "word_count"    : int,
    }
    """
    if fitz is None:
        raise ImportError(
            "PyMuPDF is required: pip install pymupdf --break-system-packages"
        )

    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    zero_idx = pdf_page_num - 1          # fitz uses 0-based indexing

    with fitz.open(str(pdf_path)) as doc:
        if zero_idx < 0 or zero_idx >= len(doc):
            raise ValueError(
                f"pdf_page_num={pdf_page_num} is out of range "
                f"(PDF has {len(doc)} pages)"
            )
        page = doc[zero_idx]
        raw = page.get_text("text")      # plain text extraction

    markdown = _clean_text(raw)
    word_count = len(markdown.split())

    if word_count <= _EMPTY_WORD_THRESHOLD or pdf_page_num in _SPARSE_PAGES and word_count < _SPARSE_WORD_THRESHOLD:
        quality = "empty" if word_count <= _EMPTY_WORD_THRESHOLD else "sparse"
    elif pdf_page_num in _SPARSE_PAGES:
        quality = "sparse"
    elif word_count < _SPARSE_WORD_THRESHOLD:
        quality = "sparse"
    else:
        quality = "rich"

    return {
        "pdf_page_num": pdf_page_num,
        "markdown":     markdown,
        "text_quality": quality,
        "word_count":   word_count,
    }


def extract_all_pages(
    pdf_path: str | Path,
) -> list[dict]:
    """
    Convenience wrapper: extract text from every page in the PDF.
    Returns a list of extract_page_text() dicts, ordered by page number.
    """
    pdf_path = Path(pdf_path)
    if fitz is None:
        raise ImportError("PyMuPDF is required.")

    with fitz.open(str(pdf_path)) as doc:
        total = len(doc)

    results = []
    for n in range(1, total + 1):
        results.append(extract_page_text(pdf_path, n))
    return results


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clean_text(raw: str) -> str:
    """Normalise whitespace, remove hyphenated line breaks, strip noise."""
    if not raw:
        return ""

    # Merge hyphenated line-breaks (e.g. "com-\npound" → "compound")
    text = re.sub(r"-\n", "", raw)

    # Collapse runs of whitespace / multiple blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)

    # Strip page-number artefacts: a lone digit on its own line (book page nos)
    text = re.sub(r"(?m)^\s*\d{1,3}\s*$", "", text)

    # Strip common OCR noise from musical symbols that land as garbage chars
    text = re.sub(r"[^\x20-\x7E\n]", " ", text)

    return text.strip()


# ---------------------------------------------------------------------------
# CLI convenience
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys, json

    if len(sys.argv) < 3:
        print("Usage: python extract_page_text.py <pdf_path> <page_num>")
        sys.exit(1)

    result = extract_page_text(sys.argv[1], int(sys.argv[2]))
    print(json.dumps(result, indent=2))
