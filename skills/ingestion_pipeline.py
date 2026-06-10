"""
skills/ingestion_pipeline.py
-----------------------------
Skill: runs the complete offline ingestion for one PDF book.

Pipeline per page
-----------------
  1. extract_page_text()     — PDF page → markdown + quality flag
  2. convert_notation()      — MXL → JSON abstract (llm_notation_abstract)
  3. convert_notation()      — MXL → DSL text     (llm_notation_dsl)
  4. Assemble vault entry with full source traceability fields

Vault structure
---------------
Every entry is tagged with:
  source_book_id  — derived from the PDF filename stem (e.g. "trinity_grade3_theory")
  source_pdf      — relative path to the source PDF
  pdf_page_num    — 1-indexed page number within this PDF
  book_page_label — the page number printed in the book (configurable offset)

This ensures RAG content from Grade 3, Grade 4, etc. books can coexist
in the same vault and be filtered by source at retrieval time.

MXL filename convention
-----------------------
  <pdf_stem>_page_<N>.mxl   (e.g. trinity_grade3_theory_page_1.mxl)
  where N == pdf_page_num (1-indexed)

PNG filename convention
-----------------------
  output/pages/page_<NNN>.png   (zero-padded 3-digit pdf_page_num)

Usage
-----
  python -m skills.ingestion_pipeline \\
      --pdf   data/visual_assets/trinity_grade3_theory.pdf \\
      --mxl   data/grade3_theory_mxl_extracted \\
      --vault local_vault.json
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from tools.extract_page_text import extract_page_text
from tools.convert_notation import convert_notation

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public entry-point
# ---------------------------------------------------------------------------

def run_ingestion(
    pdf_path:       str | Path,
    mxl_dir:        str | Path,
    vault_path:     str | Path   = "local_vault.json",
    book_page_offset: int        = 1,   # pdf_page 1 → book_page label 2 for Grade 3
    pages:          list[int] | None = None,   # None → all pages
    overwrite:      bool         = False,
) -> dict:
    """
    Ingest one PDF book and merge results into local_vault.json.

    Parameters
    ----------
    pdf_path         : path to the source PDF
    mxl_dir          : directory containing the extracted MXL files
    vault_path       : where to write / update local_vault.json
    book_page_offset : printed_page_number = pdf_page_num + book_page_offset
                       (Grade 3 PDF starts at book page 2, so offset=1)
    pages            : list of specific pdf_page_nums to (re)process;
                       None means process every page in the PDF
    overwrite        : if False, skip pages already in the vault

    Returns
    -------
    dict — the updated vault (also written to vault_path)
    """
    import fitz  # PyMuPDF — confirmed available in requirements

    pdf_path  = Path(pdf_path)
    mxl_dir   = Path(mxl_dir)
    vault_path = Path(vault_path)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if not mxl_dir.is_dir():
        raise FileNotFoundError(f"MXL directory not found: {mxl_dir}")

    # Derive canonical book_id from the PDF filename stem
    book_id = _make_book_id(pdf_path)

    # Detect total page count
    with fitz.open(str(pdf_path)) as doc:
        total_pages = len(doc)

    page_nums = pages if pages else list(range(1, total_pages + 1))
    log.info("Book ID   : %s", book_id)
    log.info("PDF path  : %s", pdf_path)
    log.info("Total PDF pages: %d | Pages to process: %d", total_pages, len(page_nums))

    # Load or initialise vault
    vault = _load_vault(vault_path)

    # Ensure book record exists
    if book_id not in vault["books"]:
        vault["books"][book_id] = {
            "book_id":         book_id,
            "title":           _infer_title(pdf_path),
            "grade":           _infer_grade(pdf_path),
            "exam_board":      "Trinity College London",
            "source_pdf":      str(pdf_path),
            "pdf_page_count":  total_pages,
            "book_page_offset": book_page_offset,
            "ingested_at":     _now(),
            "pages":           {},
        }
    else:
        vault["books"][book_id]["pdf_page_count"]    = total_pages
        vault["books"][book_id]["last_updated"]       = _now()

    pages_dict = vault["books"][book_id]["pages"]

    # Process each page
    success = 0
    skipped = 0
    errors  = 0

    for pdf_page_num in page_nums:
        page_key = str(pdf_page_num)

        if not overwrite and page_key in pages_dict:
            log.debug("Page %d already in vault — skipping.", pdf_page_num)
            skipped += 1
            continue

        try:
            entry = _process_page(
                pdf_path       = pdf_path,
                mxl_dir        = mxl_dir,
                pdf_page_num   = pdf_page_num,
                book_page_offset = book_page_offset,
                book_id        = book_id,
            )
            pages_dict[page_key] = entry
            success += 1
            log.info(
                "Page %2d/%d | quality=%-6s | notation=%s",
                pdf_page_num, total_pages,
                entry["text_quality"],
                "✓" if entry["mxl_path"] else "✗",
            )
        except Exception as exc:
            log.error("Page %d failed: %s", pdf_page_num, exc)
            errors += 1

    # Save vault
    _save_vault(vault, vault_path)

    log.info(
        "Ingestion complete — success=%d skipped=%d errors=%d | vault: %s",
        success, skipped, errors, vault_path,
    )
    return vault


# ---------------------------------------------------------------------------
# Per-page processor
# ---------------------------------------------------------------------------

def _process_page(
    pdf_path:         Path,
    mxl_dir:          Path,
    pdf_page_num:     int,
    book_page_offset: int,
    book_id:          str,
) -> dict:
    """Build one vault entry for a single PDF page."""

    # --- Text extraction ---
    text_result = extract_page_text(pdf_path, pdf_page_num)

    # --- MXL lookup ---
    mxl_path  = _find_mxl(mxl_dir, pdf_path, pdf_page_num)
    mxl_abstract = None
    mxl_dsl      = None

    if mxl_path:
        try:
            mxl_abstract = convert_notation(
                mxl_path,
                output_format="json",
                book_id=book_id,
                pdf_page_num=pdf_page_num,
            )
        except Exception as exc:
            log.warning("Page %d JSON conversion failed: %s", pdf_page_num, exc)

        try:
            mxl_dsl = convert_notation(
                mxl_path,
                output_format="dsl",
                book_id=book_id,
                pdf_page_num=pdf_page_num,
            )
        except Exception as exc:
            log.warning("Page %d DSL conversion failed: %s", pdf_page_num, exc)

    # --- PNG path ---
    png_path = _find_png(pdf_path, pdf_page_num)

    return {
        # Traceability — ALWAYS present
        "source_book_id":    book_id,
        "source_pdf":        str(pdf_path),
        "pdf_page_num":      pdf_page_num,
        "book_page_label":   str(pdf_page_num + book_page_offset),

        # Text layer
        "markdown":          text_result["markdown"],
        "text_quality":      text_result["text_quality"],
        "word_count":        text_result["word_count"],

        # Notation layer (None if no MXL found)
        "mxl_path":               str(mxl_path) if mxl_path else None,
        "llm_notation_abstract":  mxl_abstract,
        "llm_notation_dsl":       mxl_dsl,

        # Visual fallback
        "page_png_path":     str(png_path) if png_path else None,

        # Syllabus links (populated by knowledge_base later)
        "topic_ids":         [],

        "ingested_at":       _now(),
    }


# ---------------------------------------------------------------------------
# File finders
# ---------------------------------------------------------------------------

def _find_mxl(mxl_dir: Path, pdf_path: Path, pdf_page_num: int) -> Path | None:
    """
    Locate the MXL file for a given PDF page.

    Convention: <pdf_stem>_page_<N>.mxl
    e.g. trinity_grade3_theory_page_1.mxl
    """
    stem = pdf_path.stem  # e.g. "trinity_grade3_theory"
    candidate = mxl_dir / f"{stem}_page_{pdf_page_num}.mxl"
    if candidate.exists():
        return candidate

    # Fallback: any .mxl / .musicxml containing page number
    for ext in (".mxl", ".musicxml"):
        candidate2 = mxl_dir / f"{stem}_page_{pdf_page_num}{ext}"
        if candidate2.exists():
            return candidate2

    return None


def _find_png(pdf_path: Path, pdf_page_num: int) -> Path | None:
    """
    Locate the PNG render for a given PDF page.
    Convention: output/pages/page_<NNN>.png  (relative to project root)
    """
    png_name = f"page_{pdf_page_num:03d}.png"
    # Try relative to current working directory
    candidate = Path("output") / "pages" / png_name
    if candidate.exists():
        return candidate
    # Try relative to PDF location
    candidate2 = pdf_path.parent.parent / "output" / "pages" / png_name
    if candidate2.exists():
        return candidate2
    return None


# ---------------------------------------------------------------------------
# Vault I/O
# ---------------------------------------------------------------------------

def _load_vault(vault_path: Path) -> dict:
    if vault_path.exists():
        with vault_path.open(encoding="utf-8") as fh:
            return json.load(fh)
    return {
        "vault_meta": {
            "version":    "1.0",
            "created_at": _now(),
            "description": (
                "Multi-book music theory knowledge vault. "
                "All pages are tagged with source_book_id so RAG can filter "
                "by grade/source or search across all books."
            ),
        },
        "books": {},
    }


def _save_vault(vault: dict, vault_path: Path) -> None:
    vault_path.parent.mkdir(parents=True, exist_ok=True)
    with vault_path.open("w", encoding="utf-8") as fh:
        json.dump(vault, fh, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_book_id(pdf_path: Path) -> str:
    """Convert PDF filename to snake_case book ID.
    E.g. 'trinity_grade3_theory.pdf' → 'trinity_grade3_theory'
    """
    return pdf_path.stem.lower().replace("-", "_").replace(" ", "_")


def _infer_title(pdf_path: Path) -> str:
    """Best-effort human title from filename."""
    stem = pdf_path.stem.replace("_", " ").title()
    return stem


def _infer_grade(pdf_path: Path) -> int | None:
    """Extract grade number from filename if present."""
    import re
    m = re.search(r"grade\s*(\d+)", pdf_path.stem, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Ingest a Trinity music theory PDF into local_vault.json"
    )
    parser.add_argument(
        "--pdf",   required=True,
        help="Path to the source PDF (e.g. data/visual_assets/trinity_grade3_theory.pdf)"
    )
    parser.add_argument(
        "--mxl",   required=True,
        help="Directory containing extracted MXL files"
    )
    parser.add_argument(
        "--vault", default="local_vault.json",
        help="Output vault path (default: local_vault.json)"
    )
    parser.add_argument(
        "--offset", type=int, default=1,
        help="book_page = pdf_page + offset (default 1 for Grade 3)"
    )
    parser.add_argument(
        "--pages", nargs="*", type=int, default=None,
        help="Specific PDF page numbers to process (default: all)"
    )
    parser.add_argument(
        "--overwrite", action="store_true",
        help="Re-process pages already present in the vault"
    )

    args = parser.parse_args()

    run_ingestion(
        pdf_path         = args.pdf,
        mxl_dir          = args.mxl,
        vault_path       = args.vault,
        book_page_offset = args.offset,
        pages            = args.pages,
        overwrite        = args.overwrite,
    )
