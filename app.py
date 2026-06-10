"""
app.py
------
Terminal chat harness for development and testing.
Uses the same tools and skills as the Streamlit UI so behaviour is identical.

Usage
-----
    # Local Ollama
    python app.py --book trinity_grade3_theory --page 6

    # Cloud Claude
    python app.py --book trinity_grade3_theory --page 6 --engine claude

    # Specific pages smoke-test
    python app.py --smoke-test
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from skills.rag_retriever    import retrieve_context
from skills.prompt_builder   import (
    build_system_prompt, build_user_turn,
    select_challenge_question, evaluate_answer,
)
from skills.progress_tracker import ProgressTracker
from skills.knowledge_base   import get_units_for_page, get_topic_label_for_page
from tools.llm_client        import generate_response


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

VAULT_PATH    = "local_vault.json"
SYLLABUS_PATH = "config/syllabus_content.json"
PROGRESS_PATH = "data/progress.json"


# ---------------------------------------------------------------------------
# Main chat loop
# ---------------------------------------------------------------------------

def run_chat(
    book_id:      str  = "trinity_grade3_theory",
    pdf_page_num: int  = 1,
    engine:       str  = "local",
) -> None:

    book_page   = pdf_page_num + 1          # Grade 3: book page = pdf page + 1
    topic_label = get_topic_label_for_page(pdf_page_num, book_id, SYLLABUS_PATH)
    tracker     = ProgressTracker(book_id, PROGRESS_PATH)
    unit_ids    = [u["unit_id"] for u in
                   get_units_for_page(pdf_page_num, book_id, SYLLABUS_PATH)]

    tracker.record_page_visit(pdf_page_num, unit_ids)

    print(f"\n{'='*60}")
    print(f"  Trinity Music Theory Tutor — Terminal Mode")
    print(f"  Book: {book_id}  |  Page: {book_page} ({topic_label})")
    print(f"  Engine: {engine}")
    print(f"{'='*60}")
    print("  Commands:  'challenge' — get a practice question")
    print("             'quit' or Ctrl-C — exit")
    print(f"{'='*60}\n")

    history: list[dict] = []
    challenge_mode      = False
    current_question    = None

    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        # --- Challenge trigger ---
        if user_input.lower() == "challenge":
            q = None
            for uid in unit_ids:
                asked = tracker.get_asked_question_ids(uid)
                q = select_challenge_question(uid, book_id, asked, SYLLABUS_PATH)
                if q:
                    q = {**q, "unit_id": uid}
                    break

            if q is None:
                print("\nTutor: You've answered all practice questions for this topic! "
                      "Great work.\n")
                continue

            challenge_mode   = True
            current_question = q
            print(f"\nTutor: Practice question —\n\n  {q['question']}\n")
            continue

        # --- Context retrieval ---
        try:
            context = retrieve_context(
                query        = user_input,
                pdf_page_num = pdf_page_num,
                book_id      = book_id,
                vault_path   = VAULT_PATH,
            )
        except FileNotFoundError:
            print(
                "\nTutor: I can't find the knowledge vault. "
                "Please run the ingestion pipeline first:\n"
                "  python -m skills.ingestion_pipeline "
                "--pdf data/visual_assets/trinity_grade3_theory.pdf "
                "--mxl data/grade3_theory_mxl_extracted\n"
            )
            continue

        # --- Challenge evaluation ---
        challenge_block = None
        mode = "open_chat"

        if challenge_mode and current_question:
            correct = evaluate_answer(
                student_answer  = user_input,
                correct_answer  = current_question["correct_answer"],
                accept_variants = current_question.get("accept_variants", []),
            )
            tracker.record_attempt(
                current_question["unit_id"],
                current_question["question_id"],
                correct,
            )
            challenge_block = {
                "question":       current_question["question"],
                "student_answer": user_input,
                "correct_answer": current_question["correct_answer"],
                "is_correct":     correct,
            }
            mode = "challenge"
            if correct:
                challenge_mode   = False
                current_question = None

        # --- Prompt assembly ---
        system_prompt = build_system_prompt(
            context          = context,
            pdf_page_num     = pdf_page_num,
            book_id          = book_id,
            book_page_label  = str(book_page),
            topic_title      = topic_label,
            mode             = mode,
            challenge_block  = challenge_block,
        )

        # --- LLM call ---
        history.append({"role": "user", "content": user_input})

        try:
            reply = generate_response(
                system_prompt = system_prompt,
                user_message  = build_user_turn(user_input),
                engine        = engine,
            )
        except Exception as exc:
            reply = f"[LLM error: {exc}]"

        history.append({"role": "assistant", "content": reply})
        print(f"\nTutor: {reply}\n")


# ---------------------------------------------------------------------------
# Smoke-test — runs a quick check across key pages and prints pass/fail
# ---------------------------------------------------------------------------

_SMOKE_TESTS = [
    (6,  "What does 6/8 mean?",                              "compound"),
    (18, "What is different about melodic minor going up?",  "sixth"),
    (19, "How many sharps does D major have?",               "two"),
    (28, "What is a major 6th?",                             "semitone"),
    (32, "What Roman numeral labels the dominant triad?",    "V"),
    (47, "What is a perfect cadence?",                       "dominant"),
    (50, "What does Vivo mean?",                             "lively"),
]


def run_smoke_test(book_id: str, engine: str) -> None:
    print(f"\nSmoke test — {len(_SMOKE_TESTS)} queries\n{'='*50}")
    passed = 0
    for page, query, keyword in _SMOKE_TESTS:
        try:
            context = retrieve_context(query, page, book_id, VAULT_PATH)
            system  = build_system_prompt(
                context         = context,
                pdf_page_num    = page,
                book_id         = book_id,
                book_page_label = str(page + 1),
                topic_title     = get_topic_label_for_page(page, book_id),
                mode            = "open_chat",
            )
            reply = generate_response(
                system_prompt = system,
                user_message  = query,
                engine        = engine,
            )
            ok = keyword.lower() in reply.lower()
            status = "✅" if ok else "❌"
            if ok:
                passed += 1
        except Exception as exc:
            status = f"💥 {exc}"
            reply  = ""

        print(f"  {status}  p.{page+1:02d}  {query[:45]:<45}")
        if not ok and reply:
            print(f"         Reply snippet: {reply[:100]}")

    print(f"\n{'='*50}")
    print(f"  Passed: {passed}/{len(_SMOKE_TESTS)}")
    print(f"{'='*50}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Trinity Music Theory Tutor — terminal mode"
    )
    parser.add_argument(
        "--book",    default="trinity_grade3_theory",
        help="Book ID (default: trinity_grade3_theory)"
    )
    parser.add_argument(
        "--page",    type=int, default=1,
        help="Starting PDF page number, 1-indexed (default: 1)"
    )
    parser.add_argument(
        "--engine",  default="local", choices=["local", "claude"],
        help="LLM backend (default: local)"
    )
    parser.add_argument(
        "--smoke-test", action="store_true",
        help="Run smoke tests across key pages and exit"
    )

    args = parser.parse_args()

    if args.smoke_test:
        run_smoke_test(args.book, args.engine)
    else:
        run_chat(
            book_id      = args.book,
            pdf_page_num = args.page,
            engine       = args.engine,
        )
