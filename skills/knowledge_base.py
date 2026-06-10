"""
skills/knowledge_base.py
-------------------------
Skill: structured music theory knowledge tied to specific source books.

Loads config/syllabus_content.json and exposes clean lookup functions
so the orchestrator can inject relevant theory rules into the LLM prompt
without parsing JSON directly.

Caching strategy
----------------
Uses st.cache_data when running inside Streamlit (fast UI reruns),
falls back to functools.lru_cache for terminal / test use.
Both behave identically from the caller's perspective.
"""

from __future__ import annotations

import json
from pathlib import Path


_DEFAULT_SYLLABUS_PATH = Path(__file__).parent.parent / "config" / "syllabus_content.json"


# ---------------------------------------------------------------------------
# Cache decorator — Streamlit-aware
# ---------------------------------------------------------------------------

def _make_cache():
    """Return st.cache_data if Streamlit is active, else lru_cache."""
    try:
        import streamlit as st
        return st.cache_data(show_spinner=False)
    except Exception:
        from functools import lru_cache
        return lru_cache(maxsize=8)


_cache = _make_cache()


@_cache
def _load_syllabus(syllabus_path: str) -> dict:
    """Load and cache the syllabus JSON. Keyed by path string."""
    path = Path(syllabus_path)
    if not path.exists():
        raise FileNotFoundError(f"Syllabus not found: {path}")
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _get_syllabus(syllabus_path: str | Path | None) -> dict:
    path = str(syllabus_path) if syllabus_path else str(_DEFAULT_SYLLABUS_PATH)
    return _load_syllabus(path)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_units_for_page(
    pdf_page_num:  int,
    book_id:       str,
    syllabus_path: str | Path | None = None,
) -> list[dict]:
    """
    Return all syllabus units whose pdf_pages include the given PDF page number.

    Parameters
    ----------
    pdf_page_num  : 1-indexed PDF page number
    book_id       : e.g. "trinity_grade3_theory"
    syllabus_path : override path to syllabus_content.json

    Returns
    -------
    list of unit dicts (may be empty if page has no registered topic)
    """
    syllabus = _get_syllabus(syllabus_path)
    units    = syllabus.get("books", {}).get(book_id, {}).get("units", [])
    return [u for u in units if pdf_page_num in u.get("pdf_pages", [])]


def get_unit_by_id(
    unit_id:       str,
    book_id:       str,
    syllabus_path: str | Path | None = None,
) -> dict | None:
    """Return the unit dict for a given unit_id, or None if not found."""
    syllabus = _get_syllabus(syllabus_path)
    units    = syllabus.get("books", {}).get(book_id, {}).get("units", [])
    for u in units:
        if u.get("unit_id") == unit_id:
            return u
    return None


def get_theory_rules_for_page(
    pdf_page_num:  int,
    book_id:       str,
    syllabus_path: str | Path | None = None,
) -> str:
    """
    Return a formatted string of theory rules for the given page,
    ready for injection into the LLM system prompt.

    Returns empty string if the page has no registered topic.
    """
    units = get_units_for_page(pdf_page_num, book_id, syllabus_path)
    if not units:
        return ""

    lines: list[str] = []
    for unit in units:
        lines.append(f"## {unit['title']}")

        for label, key in [
            ("Learning objectives", "learning_objectives"),
            ("Core rules",          "core_rules"),
            ("Memory anchors",      "memory_anchors"),
        ]:
            items = unit.get(key, [])
            if items:
                lines.append(f"{label}:")
                for item in items:
                    lines.append(f"  • {item}")

        misconceptions = unit.get("common_misconceptions", [])
        if misconceptions:
            lines.append("Common mistakes to watch for:")
            for mc in misconceptions:
                lines.append(f"  ✗ {mc}")

        tips = unit.get("teaching_tips", [])
        if tips:
            lines.append("Teaching tips:")
            for tip in tips:
                lines.append(f"  → {tip}")

        lines.append("")

    return "\n".join(lines).strip()


def get_topic_label_for_page(
    pdf_page_num:  int,
    book_id:       str,
    syllabus_path: str | Path | None = None,
) -> str:
    """
    Return a short display label like "Compound Time Signatures (p.7–8)".
    Used by the Streamlit UI page selector dropdown.
    """
    units = get_units_for_page(pdf_page_num, book_id, syllabus_path)
    if not units:
        return f"Page {pdf_page_num}"

    first  = units[0]
    pages  = first.get("pdf_pages", [pdf_page_num])
    offset = 1  # Grade 3: pdf_page + 1 = book_page

    if len(pages) > 1:
        page_label = f"p.{min(pages) + offset}–{max(pages) + offset}"
    else:
        page_label = f"p.{pages[0] + offset}"

    return f"{first['title']} ({page_label})"


def get_all_page_labels(
    book_id:         str,
    total_pdf_pages: int,
    syllabus_path:   str | Path | None = None,
) -> dict[int, str]:
    """
    Return {pdf_page_num: label} for every page in the book.
    Pages without a topic get a generic label.
    """
    return {
        pnum: get_topic_label_for_page(pnum, book_id, syllabus_path)
        for pnum in range(1, total_pdf_pages + 1)
    }


def list_books(syllabus_path: str | Path | None = None) -> list[str]:
    """Return all book_ids registered in the syllabus."""
    syllabus = _get_syllabus(syllabus_path)
    return list(syllabus.get("books", {}).keys())


def get_book_meta(
    book_id:       str,
    syllabus_path: str | Path | None = None,
) -> dict:
    """Return the top-level metadata dict for a book."""
    syllabus = _get_syllabus(syllabus_path)
    return syllabus.get("books", {}).get(book_id, {})


def reload_syllabus() -> None:
    """
    Clear the syllabus cache (call after updating syllabus_content.json).
    Works for both Streamlit and lru_cache variants.
    """
    try:
        _load_syllabus.clear()          # st.cache_data
    except AttributeError:
        _load_syllabus.cache_clear()    # lru_cache


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    book  = sys.argv[1] if len(sys.argv) > 1 else "trinity_grade3_theory"
    pnum  = int(sys.argv[2]) if len(sys.argv) > 2 else 6

    print(f"Units for book={book!r}  page={pnum}:")
    for unit in get_units_for_page(pnum, book):
        print(f"  {unit['unit_id']}: {unit['title']}")

    print("\nFormatted rules:\n")
    print(get_theory_rules_for_page(pnum, book))
