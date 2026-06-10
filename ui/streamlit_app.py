"""
ui/streamlit_app.py
--------------------
Main MVP user interface — Trinity Music Theory Tutor.

Run with:
    streamlit run ui/streamlit_app.py

Performance fixes in this version
-----------------------------------
  1. All helper functions defined BEFORE the layout code that calls them
  2. Vault and syllabus loaded via st.cache_data (one disk read per session)
  3. OSMD HTML cached per mxl_path (skips music21 re-parse on every rerun)
  4. LLM responses streamed token-by-token (feels instant)
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow imports from project root when running as `streamlit run ui/streamlit_app.py`
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import streamlit.components.v1 as components

from skills.rag_retriever    import retrieve_context, get_page_data, reload_vault
from skills.prompt_builder   import (
    build_system_prompt, build_user_turn,
    select_challenge_question, evaluate_answer,
)
from skills.progress_tracker import ProgressTracker
from skills.knowledge_base   import (
    get_units_for_page,
    get_topic_label_for_page,
    reload_syllabus,
)
from tools.llm_client  import generate_response_stream, get_active_engine
from tools.render_osmd import render_osmd_from_file


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VAULT_PATH      = "local_vault.json"
SYLLABUS_PATH   = "config/syllabus_content.json"
PROGRESS_PATH   = "data/progress.json"
BOOK_ID         = "trinity_grade3_theory"
TOTAL_PDF_PAGES = 62
PDF_PAGE_OFFSET = 1   # pdf_page + 1 = book_page_label for Grade 3


# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title            = "Trinity Grade 3 — Music Theory Tutor",
    page_icon             = "🎵",
    layout                = "wide",
    initial_sidebar_state = "collapsed",
)

st.markdown("""
<style>
  .notation-frame  { border:1px solid #e0e0e0; border-radius:8px;
                     background:#fafafa; padding:4px; }
  .prog-label      { font-size:12px; color:#777; margin-bottom:2px; }
  .topic-header    { font-size:15px; font-weight:600; color:#3a3a6e;
                     margin-bottom:4px; }
  .page-text       { font-size:13.5px; line-height:1.6; color:#333; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

def _init_state() -> None:
    defaults = {
        "messages":         [],
        "active_pdf_page":  1,
        "engine":           get_active_engine(),
        "challenge_mode":   False,
        "current_question": None,
        "current_unit_ids": [],
        "asked_questions":  set(),
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_state()


# ---------------------------------------------------------------------------
# Cached helpers
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def _build_page_options() -> dict[str, int]:
    """Build {display_label: pdf_page_num} for the page selector."""
    options: dict[str, int] = {}
    for pnum in range(1, TOTAL_PDF_PAGES + 1):
        book_page = pnum + PDF_PAGE_OFFSET
        label     = get_topic_label_for_page(pnum, BOOK_ID, SYLLABUS_PATH)
        display   = f"p.{book_page}  {label}"
        options[display] = pnum
    return options


@st.cache_data(show_spinner=False)
def _get_osmd_html(mxl_path: str, pdf_page_num: int) -> str:
    """Render MXL → OSMD HTML. Cached per mxl_path so music21 only runs once."""
    return render_osmd_from_file(
        mxl_path     = mxl_path,
        book_id      = BOOK_ID,
        pdf_page_num = pdf_page_num,
        title        = f"Page {pdf_page_num + PDF_PAGE_OFFSET}",
        height_px    = 300,
        zoom         = 0.85,
    )


# ---------------------------------------------------------------------------
# Helper functions  (MUST be defined before the layout code below)
# ---------------------------------------------------------------------------

def _show_png_fallback(page_data: dict, active_page: int) -> None:
    """Show PNG page render when no MXL is available."""
    png_path = page_data.get("page_png_path") if page_data else None
    if png_path and Path(png_path).exists():
        st.image(png_path, use_container_width=True)
    else:
        candidate = Path("output") / "pages" / f"page_{active_page:03d}.png"
        if candidate.exists():
            st.image(str(candidate), use_container_width=True)
        else:
            st.info("No visual available for this page.")


def _start_challenge() -> None:
    """Select and present a challenge question for the active topic."""
    unit_ids = st.session_state.current_unit_ids
    tracker  = ProgressTracker(BOOK_ID, PROGRESS_PATH)

    if not unit_ids:
        st.session_state.messages.append({
            "role":    "assistant",
            "content": "There are no practice questions for this page yet. "
                       "Try a topic page like Compound Time or Intervals!",
        })
        return

    question   = None
    chosen_uid = None
    for uid in unit_ids:
        asked = tracker.get_asked_question_ids(uid)
        q     = select_challenge_question(uid, BOOK_ID, asked, SYLLABUS_PATH)
        if q:
            question   = q
            chosen_uid = uid
            break

    if question is None:
        st.session_state.messages.append({
            "role":    "assistant",
            "content": "You've answered all the practice questions for this topic! 🎉 "
                       "Move on to the next topic or ask me anything.",
        })
        return

    st.session_state.challenge_mode    = True
    st.session_state.current_question  = {**question, "unit_id": chosen_uid}
    st.session_state.messages.append({
        "role":    "assistant",
        "content": f"**Practice question:**\n\n{question['question']}",
    })


def _handle_user_input(user_input: str) -> None:
    """
    Process a student message — free chat or challenge answer.
    Streams the LLM reply token-by-token directly into the chat panel.
    """
    active_page = st.session_state.active_pdf_page
    book_page   = active_page + PDF_PAGE_OFFSET
    topic_label = get_topic_label_for_page(active_page, BOOK_ID, SYLLABUS_PATH)
    tracker     = ProgressTracker(BOOK_ID, PROGRESS_PATH)

    # Append student turn immediately so it appears before the LLM response
    st.session_state.messages.append({"role": "user", "content": user_input})

    # --- Context retrieval ---
    try:
        context = retrieve_context(
            query        = user_input,
            pdf_page_num = active_page,
            book_id      = BOOK_ID,
            vault_path   = VAULT_PATH,
        )
    except FileNotFoundError:
        st.session_state.messages.append({
            "role":    "assistant",
            "content": "I can't find the knowledge vault. "
                       "Please run the ingestion pipeline first.",
        })
        return

    # --- Challenge evaluation ---
    challenge_block = None
    mode = "open_chat"

    if st.session_state.challenge_mode and st.session_state.current_question:
        q = st.session_state.current_question
        correct = evaluate_answer(
            student_answer  = user_input,
            correct_answer  = q["correct_answer"],
            accept_variants = q.get("accept_variants", []),
        )
        tracker.record_attempt(q["unit_id"], q["question_id"], correct)
        challenge_block = {
            "question":       q["question"],
            "student_answer": user_input,
            "correct_answer": q["correct_answer"],
            "is_correct":     correct,
        }
        mode = "challenge"
        if correct:
            st.session_state.challenge_mode   = False
            st.session_state.current_question = None

    # --- Prompt assembly ---
    system_prompt = build_system_prompt(
        context          = context,
        pdf_page_num     = active_page,
        book_id          = BOOK_ID,
        book_page_label  = str(book_page),
        topic_title      = topic_label,
        mode             = mode,
        challenge_block  = challenge_block,
    )

    # --- Streaming LLM call ---
    full_reply = ""
    try:
        with st.chat_message("assistant"):
            placeholder = st.empty()
            for chunk in generate_response_stream(
                system_prompt = system_prompt,
                user_message  = build_user_turn(user_input),
                engine        = st.session_state.engine,
            ):
                full_reply += chunk
                placeholder.markdown(full_reply + "▌")
            placeholder.markdown(full_reply)

    except Exception as exc:
        full_reply = (
            f"⚠️ LLM connection error: `{exc}`\n\n"
            f"• Local: make sure Ollama is running (`ollama serve`)\n"
            f"• Cloud: check `ANTHROPIC_API_KEY` is set"
        )
        st.chat_message("assistant").markdown(full_reply)

    st.session_state.messages.append({"role": "assistant", "content": full_reply})


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("⚙️ Settings")

    engine_choice = st.radio(
        "LLM Engine",
        ["local (Ollama)", "cloud (Claude)"],
        index=0 if st.session_state.engine == "local" else 1,
        help=(
            "Local uses Ollama (qwen2.5:3b — fast, free, private).\n"
            "Cloud uses Claude API (requires ANTHROPIC_API_KEY)."
        ),
    )
    st.session_state.engine = "local" if "local" in engine_choice else "claude"

    st.divider()

    if st.button("🔄 Reload vault + syllabus"):
        reload_vault()
        reload_syllabus()
        _build_page_options.clear()
        _get_osmd_html.clear()
        st.success("Cache cleared — reload complete.")

    if st.button("🗑️ Clear chat"):
        st.session_state.messages       = []
        st.session_state.challenge_mode = False
        st.session_state.current_question = None
        st.rerun()

    st.divider()
    st.caption(
        "First run? Build the vault:\n\n"
        "```\npython -m skills.ingestion_pipeline "
        "--pdf data/visual_assets/trinity_grade3_theory.pdf "
        "--mxl data/grade3_theory_mxl_extracted\n```"
    )


# ---------------------------------------------------------------------------
# Vault check
# ---------------------------------------------------------------------------

if not Path(VAULT_PATH).exists():
    st.error(
        f"**Vault not found:** `{VAULT_PATH}`\n\n"
        "Run the ingestion pipeline first:\n"
        "```\npython -m skills.ingestion_pipeline "
        "--pdf data/visual_assets/trinity_grade3_theory.pdf "
        "--mxl data/grade3_theory_mxl_extracted\n```"
    )
    st.stop()


# ---------------------------------------------------------------------------
# Page selector
# ---------------------------------------------------------------------------

page_options  = _build_page_options()
option_labels = list(page_options.keys())

current_label = next(
    (lbl for lbl, n in page_options.items()
     if n == st.session_state.active_pdf_page),
    option_labels[0],
)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

left_col, right_col = st.columns([1.1, 0.9])


# ============================================================
# LEFT — Lesson panel
# ============================================================

with left_col:
    st.markdown("#### 📖 Lesson")

    selected_label = st.selectbox(
        "Select page",
        options          = option_labels,
        index            = option_labels.index(current_label),
        label_visibility = "collapsed",
    )
    new_page = page_options[selected_label]

    # On page change: update state and record visit
    if new_page != st.session_state.active_pdf_page:
        st.session_state.active_pdf_page  = new_page
        st.session_state.challenge_mode   = False
        st.session_state.current_question = None
        unit_ids = [
            u["unit_id"]
            for u in get_units_for_page(new_page, BOOK_ID, SYLLABUS_PATH)
        ]
        st.session_state.current_unit_ids = unit_ids
        ProgressTracker(BOOK_ID, PROGRESS_PATH).record_page_visit(new_page, unit_ids)
        st.rerun()

    active_page = st.session_state.active_pdf_page
    book_page   = active_page + PDF_PAGE_OFFSET

    # Topic header
    topic_label = get_topic_label_for_page(active_page, BOOK_ID, SYLLABUS_PATH)
    st.markdown(
        f'<div class="topic-header">Book page {book_page} — {topic_label}</div>',
        unsafe_allow_html=True,
    )

    # Update unit_ids for current page
    unit_ids = [
        u["unit_id"]
        for u in get_units_for_page(active_page, BOOK_ID, SYLLABUS_PATH)
    ]
    st.session_state.current_unit_ids = unit_ids

    # Progress bar
    if unit_ids:
        tracker = ProgressTracker(BOOK_ID, PROGRESS_PATH)
        scores  = [tracker.get_mastery_score(uid) for uid in unit_ids]
        st.markdown('<div class="prog-label">Topic mastery</div>',
                    unsafe_allow_html=True)
        st.progress(sum(scores) / len(scores))

    st.divider()

    # --- Page content ---
    page_data = get_page_data(active_page, BOOK_ID, VAULT_PATH)

    if page_data is None:
        st.warning(
            f"Page {active_page} not found in vault. "
            "Re-run the ingestion pipeline."
        )
    else:
        # Notation — try MXL first, PNG fallback
        mxl_path = page_data.get("mxl_path")
        if mxl_path and Path(mxl_path).exists():
            try:
                osmd_html = _get_osmd_html(mxl_path, active_page)
                st.markdown('<div class="notation-frame">', unsafe_allow_html=True)
                components.html(osmd_html, height=320, scrolling=True)
                st.markdown('</div>', unsafe_allow_html=True)
            except Exception as exc:
                st.warning(f"Notation render failed: {exc}")
                _show_png_fallback(page_data, active_page)
        else:
            _show_png_fallback(page_data, active_page)

        # Page text
        markdown = (page_data.get("markdown") or "").strip()
        quality  = page_data.get("text_quality", "empty")

        if markdown and quality != "empty":
            with st.expander("📝 Page text", expanded=(quality == "rich")):
                st.markdown(
                    f'<div class="page-text">{markdown}</div>',
                    unsafe_allow_html=True,
                )
        elif quality == "empty":
            st.caption("This page is primarily notation. Use the rendered score above.")


# ============================================================
# RIGHT — Chat panel
# ============================================================

with right_col:
    st.markdown("#### 💬 Chat with your tutor")

    # Challenge button row
    btn_col, info_col = st.columns([1, 2])
    with btn_col:
        if st.button("🎯 Practice question", use_container_width=True):
            _start_challenge()
            st.rerun()
    with info_col:
        if st.session_state.challenge_mode:
            st.caption("Challenge mode active — type your answer below")
        else:
            st.caption("Ask anything about this topic")

    st.divider()

    # Chat history (replay previous messages)
    chat_container = st.container(height=460)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    # Input box
    user_input = st.chat_input("Type your question or answer here…")

    if user_input:
        # Show student message immediately inside the chat container
        with chat_container:
            with st.chat_message("user"):
                st.markdown(user_input)

        _handle_user_input(user_input)
        st.rerun()
