"""
tools/validate_coverage.py
---------------------------
Atomic tool: reads local_vault.json and produces a coverage report.

Reports per-book:
  - Total pages registered
  - Pages with rich / sparse / empty text
  - Pages with / without MXL notation
  - Pages completely missing from the vault
  - Any structural issues (missing required fields)

Run after skills/ingestion_pipeline.py to confirm the vault is complete.
"""

from __future__ import annotations

import json
from pathlib import Path


_REQUIRED_PAGE_FIELDS = {
    "pdf_page_num",
    "book_page_label",
    "source_book_id",
    "text_quality",
    "markdown",
}


def validate_coverage(
    vault_path: str | Path,
    expected_page_counts: dict[str, int] | None = None,
) -> dict:
    """
    Validate the vault and return a coverage report.

    Parameters
    ----------
    vault_path            : path to local_vault.json
    expected_page_counts  : e.g. {"trinity_grade3": 62}
                            If provided, missing pages are listed.

    Returns
    -------
    {
      "books": {
        "<book_id>": {
          "total_pages":         int,
          "rich_text":           int,
          "sparse_text":         int,
          "empty_text":          int,
          "with_notation":       int,
          "without_notation":    int,
          "missing_pages":       list[int],   # only if expected_page_counts given
          "structural_issues":   list[str],
        }
      },
      "overall_ok": bool,
    }
    """
    vault_path = Path(vault_path)
    if not vault_path.exists():
        raise FileNotFoundError(f"Vault not found: {vault_path}")

    with vault_path.open(encoding="utf-8") as fh:
        vault = json.load(fh)

    books_data = vault.get("books", {})
    report     = {"books": {}, "overall_ok": True}

    for book_id, book in books_data.items():
        pages = book.get("pages", {})
        expected_count = (expected_page_counts or {}).get(book_id)

        rich_text        = 0
        sparse_text      = 0
        empty_text       = 0
        with_notation    = 0
        without_notation = 0
        structural_issues: list[str] = []
        seen_pages:         set[int]  = set()

        for page_key, page_data in pages.items():
            try:
                pnum = int(page_key)
            except ValueError:
                structural_issues.append(f"Non-integer page key: {page_key!r}")
                continue

            seen_pages.add(pnum)

            # Required fields
            missing = _REQUIRED_PAGE_FIELDS - set(page_data.keys())
            if missing:
                structural_issues.append(
                    f"Page {pnum} missing fields: {', '.join(sorted(missing))}"
                )

            # Text quality tally
            quality = page_data.get("text_quality", "empty")
            if quality == "rich":
                rich_text += 1
            elif quality == "sparse":
                sparse_text += 1
            else:
                empty_text += 1

            # Notation tally
            has_notation = bool(
                page_data.get("mxl_path")
                or page_data.get("llm_notation_dsl")
                or page_data.get("llm_notation_abstract")
            )
            if has_notation:
                with_notation += 1
            else:
                without_notation += 1

        missing_pages: list[int] = []
        if expected_count is not None:
            expected_pages = set(range(1, expected_count + 1))
            missing_pages  = sorted(expected_pages - seen_pages)
            if missing_pages:
                report["overall_ok"] = False

        if structural_issues:
            report["overall_ok"] = False

        report["books"][book_id] = {
            "total_pages":       len(seen_pages),
            "rich_text":         rich_text,
            "sparse_text":       sparse_text,
            "empty_text":        empty_text,
            "with_notation":     with_notation,
            "without_notation":  without_notation,
            "missing_pages":     missing_pages,
            "structural_issues": structural_issues,
        }

    return report


def print_report(report: dict) -> None:
    """Pretty-print the coverage report to stdout."""
    for book_id, stats in report["books"].items():
        print(f"\n{'='*60}")
        print(f"Book: {book_id}")
        print(f"{'='*60}")
        print(f"  Total pages registered : {stats['total_pages']}")
        print(f"  Text quality:")
        print(f"    Rich   : {stats['rich_text']}")
        print(f"    Sparse : {stats['sparse_text']}")
        print(f"    Empty  : {stats['empty_text']}")
        print(f"  Notation:")
        print(f"    With MXL    : {stats['with_notation']}")
        print(f"    Without MXL : {stats['without_notation']}")

        if stats["missing_pages"]:
            print(f"  ⚠  Missing pages ({len(stats['missing_pages'])}): "
                  f"{stats['missing_pages'][:20]}"
                  f"{'...' if len(stats['missing_pages']) > 20 else ''}")

        if stats["structural_issues"]:
            print(f"  ⚠  Structural issues ({len(stats['structural_issues'])}):")
            for issue in stats["structural_issues"][:10]:
                print(f"     - {issue}")

    status = "✅  Vault OK" if report["overall_ok"] else "❌  Vault has issues"
    print(f"\n{status}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    vault = sys.argv[1] if len(sys.argv) > 1 else "local_vault.json"
    expected = {"trinity_grade3": 62}   # adjust if page count differs

    report = validate_coverage(vault, expected_page_counts=expected)
    print_report(report)
