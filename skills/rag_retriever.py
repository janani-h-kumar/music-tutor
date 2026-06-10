"""
skills/rag_retriever.py
------------------------
Skill: retrieves relevant context for the LLM from the vault + syllabus.

Context assembly chain
-----------------------
  1. Active page  — full text + DSL notation for the current lesson page
  2. Syllabus     — theory rules / core rules for topics on that page
  3. Keyword RAG  — top-k supporting chunks from other vault pages that
                    match the student's query terms
  4. Format       — assembled into a single string for prompt_builder

Source traceability
-------------------
Every chunk carries its source_book_id and pdf_page_num so the LLM
always knows where information came from. RAG can be filtered by
book_id or grade to keep Grade 3 responses focused on Grade 3 content.

Caching strategy
----------------
Uses st.cache_data when running inside Streamlit (eliminates repeated
disk reads on every rerun), falls back to lru_cache for terminal use.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from skills.knowledge_base import get_theory_rules_for_page


_DEFAULT_VAULT_PATH = Path("local_vault.json")
_DEFAULT_TOP_K      = 2
_MIN_WORD_SCORE     = 1


# ---------------------------------------------------------------------------
# Cache decorator — Streamlit-aware
# ---------------------------------------------------------------------------

def _make_cache():
    try:
        import streamlit as st
        return st.cache_data(show_spinner=False)
    except Exception:
        from functools import lru_cache
        return lru_cache(maxsize=4)


_cache = _make_cache()


@_cache
def _load_vault(vault_path: str) -> dict:
    """Load and cache the vault JSON. Keyed by path string."""
    path = Path(vault_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Vault not found: {path}. "
            "Run skills/ingestion_pipeline.py first."
        )
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def reload_vault() -> None:
    """Clear the vault cache (call after re-ingestion)."""
    try:
        _load_vault.clear()           # st.cache_data
    except AttributeError:
        _load_vault.cache_clear()     # lru_cache


def _get_vault(vault_path: str | Path | None) -> dict:
    path = str(vault_path) if vault_path else str(_DEFAULT_VAULT_PATH)
    return _load_vault(path)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def retrieve_context(
    query:        str,
    pdf_page_num: int,
    book_id:      str,
    vault_path:   str | Path | None = None,
    top_k:        int = _DEFAULT_TOP_K,
    grade_filter: int | None = None,
) -> str:
    """
    Build the RAG context string for a student query and active page.

    Parameters
    ----------
    query        : the student's raw question / input
    pdf_page_num : which PDF page is currently open in the UI
    book_id      : source book (e.g. "trinity_grade3_theory")
    vault_path   : path to local_vault.json (default: local_vault.json)
    top_k        : how many supporting chunks to include beyond the active page
    grade_filter : if set, restrict supporting chunks to this grade number

    Returns
    -------
    str — formatted context block for injection into the system prompt
    """
    vault = _get_vault(vault_path)

    active_page    = _get_page(vault, book_id, pdf_page_num)
    syllabus_rules = get_theory_rules_for_page(pdf_page_num, book_id)
    supporting     = _keyword_search(
        query        = query,
        vault        = vault,
        active_book  = book_id,
        active_page  = pdf_page_num,
        top_k        = top_k,
        grade_filter = grade_filter,
    )

    return _format_context(active_page, syllabus_rules, supporting, book_id)


def get_page_data(
    pdf_page_num: int,
    book_id:      str,
    vault_path:   str | Path | None = None,
) -> dict | None:
    """Return raw vault entry for one page, or None if not found."""
    vault = _get_vault(vault_path)
    return _get_page(vault, book_id, pdf_page_num)


def list_vault_books(vault_path: str | Path | None = None) -> list[str]:
    """Return all book_ids present in the vault."""
    vault = _get_vault(vault_path)
    return list(vault.get("books", {}).keys())


# ---------------------------------------------------------------------------
# Keyword search
# ---------------------------------------------------------------------------

def _keyword_search(
    query:        str,
    vault:        dict,
    active_book:  str,
    active_page:  int,
    top_k:        int,
    grade_filter: int | None,
) -> list[dict]:
    """
    Score every vault page against the query using keyword overlap.
    Returns the top_k highest-scoring pages (excluding the active page).
    """
    query_words = _tokenise(query)
    if not query_words:
        return []

    scored: list[tuple[int, dict]] = []

    for book_id, book in vault.get("books", {}).items():
        if grade_filter is not None and book.get("grade") != grade_filter:
            continue

        for page_key, page in book.get("pages", {}).items():
            if book_id == active_book and int(page_key) == active_page:
                continue

            score = _score_page(page, query_words)
            if score >= _MIN_WORD_SCORE:
                scored.append((score, page))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [page for _, page in scored[:top_k]]


def _score_page(page: dict, query_words: set[str]) -> int:
    text = " ".join([
        page.get("markdown", "") or "",
        page.get("llm_notation_dsl", "") or "",
    ]).lower()
    return len(query_words & _tokenise(text))


def _tokenise(text: str) -> set[str]:
    _STOP = {
        "the","a","an","is","in","of","to","and","or","for","with",
        "this","that","it","be","as","on","at","by","are","was","from",
        "what","how","why","can","do","does","its","you","i",
    }
    words = set(re.findall(r"[a-z]{3,}", text.lower()))
    return words - _STOP


# ---------------------------------------------------------------------------
# Context formatter
# ---------------------------------------------------------------------------

def _format_context(
    active_page:    dict | None,
    syllabus_rules: str,
    supporting:     list[dict],
    book_id:        str,
) -> str:
    parts: list[str] = []

    # Active page text
    if active_page:
        book_label = active_page.get("book_page_label", "?")
        src_id     = active_page.get("source_book_id", book_id)
        quality    = active_page.get("text_quality", "unknown")

        parts.append(
            f"[ACTIVE PAGE — source: {src_id} | "
            f"book page: {book_label} | text quality: {quality}]"
        )
        md = (active_page.get("markdown") or "").strip()
        if md:
            parts.append(md)
        else:
            parts.append("(This page is primarily notation — see NOTATION section.)")

    # Notation DSL
    if active_page:
        dsl = (active_page.get("llm_notation_dsl") or "").strip()
        if dsl:
            parts.append("\n[NOTATION ON THIS PAGE]")
            parts.append(dsl)

    # Theory rules from syllabus
    if syllabus_rules.strip():
        parts.append("\n[GRADE 3 THEORY RULES FOR THIS TOPIC]")
        parts.append(syllabus_rules.strip())

    # Supporting RAG chunks
    if supporting:
        parts.append("\n[SUPPORTING REFERENCES FROM TEXTBOOK]")
        for chunk in supporting:
            src_id   = chunk.get("source_book_id", "?")
            page_lbl = chunk.get("book_page_label", "?")
            quality  = chunk.get("text_quality", "?")
            parts.append(
                f"— source: {src_id} | book page: {page_lbl} | quality: {quality}"
            )
            chunk_md = (chunk.get("markdown") or "").strip()
            if chunk_md:
                words = chunk_md.split()
                if len(words) > 120:
                    chunk_md = " ".join(words[:120]) + " [...]"
                parts.append(chunk_md)

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------

def _get_page(vault: dict, book_id: str, pdf_page_num: int) -> dict | None:
    return (
        vault
        .get("books", {})
        .get(book_id, {})
        .get("pages", {})
        .get(str(pdf_page_num))
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    book  = sys.argv[1] if len(sys.argv) > 1 else "trinity_grade3_theory"
    page  = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    query = " ".join(sys.argv[3:]) if len(sys.argv) > 3 else "compound time signature"

    ctx = retrieve_context(query=query, pdf_page_num=page, book_id=book)
    print(ctx)
