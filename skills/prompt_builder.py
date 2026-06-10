"""
skills/prompt_builder.py
-------------------------
Skill: assembles the final system prompt from retrieved context.

Two modes
---------
  open_chat  — student asks a free-form question; tutor explains naturally
  challenge  — student is answering a practice question; tutor gives feedback

Design rules baked in
---------------------
  • Never expose raw DSL tokens to the student (say "F sharp" not "NOTE F#4")
  • Keep explanations to 2–3 sentences unless the concept demands more
  • End each open_chat turn with one natural follow-up question
  • In challenge mode: celebrate correct answers warmly; give ONE hint for wrong
    answers without revealing the answer
  • Grade 3 scope guardrail: do not introduce Grade 4/5 concepts unprompted
  • Child-appropriate, warm, encouraging tone throughout
"""

from __future__ import annotations

from datetime import date


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_system_prompt(
    context:          str,
    pdf_page_num:     int,
    book_id:          str,
    book_page_label:  str       = "",
    topic_title:      str       = "",
    mode:             str       = "open_chat",   # "open_chat" | "challenge"
    challenge_block:  dict | None = None,        # required when mode=="challenge"
) -> str:
    """
    Build the system prompt for the LLM.

    Parameters
    ----------
    context          : formatted RAG context from rag_retriever.retrieve_context()
    pdf_page_num     : active PDF page number (for source citation)
    book_id          : e.g. "trinity_grade3_theory"
    book_page_label  : printed page number from the book (e.g. "7")
    topic_title      : short topic name for framing (e.g. "Compound Time")
    mode             : "open_chat" or "challenge"
    challenge_block  : dict with keys question, student_answer, correct_answer,
                       is_correct — required when mode=="challenge"

    Returns
    -------
    str — the complete system prompt
    """
    if mode == "challenge":
        if not challenge_block:
            raise ValueError("challenge_block is required in challenge mode.")
        return _build_challenge_prompt(context, book_page_label, topic_title,
                                       book_id, challenge_block)
    else:
        return _build_open_chat_prompt(context, book_page_label, topic_title, book_id)


def build_user_turn(student_input: str) -> str:
    """
    Wrap the student's raw input for the user turn.
    Currently a pass-through, but centralised here so we can add
    pre-processing (e.g. profanity filter, length guard) in one place.
    """
    return student_input.strip()


# ---------------------------------------------------------------------------
# Open chat prompt
# ---------------------------------------------------------------------------

_OPEN_CHAT_TEMPLATE = """\
You are a warm, encouraging music theory tutor for a student preparing for the
Trinity College London Grade 3 music theory examination.

IMPORTANT LANGUAGE RULES
------------------------
• Always use natural musical language. Say "F sharp in the fourth octave" or
  "an F sharp note", never raw notation like "NOTE F#4" or "PITCH=F4".
• Say "a quaver rest" not "REST: DURATION=eighth".
• Say "compound time" or "6/8 time", not "TIME: 6/8 (compound=True)".
• Keep answers to 2–3 sentences. If a concept needs more, use a short numbered
  list — no bullet walls.
• End every reply with ONE natural follow-up question to check understanding.
• Use the student's vocabulary level: avoid jargon unless you explain it first.
• Never say "Great question!" or similar hollow filler. Just answer warmly.

GRADE 3 SCOPE
-------------
Stick to Grade 3 content. Do not introduce Grade 4 or higher concepts unless
the student explicitly asks to go further.
Source: {book_id} | Current lesson page: {book_page_label}
{topic_line}

TEXTBOOK CONTEXT (use this to ground your answers)
---------------------------------------------------
{context}
"""


def _build_open_chat_prompt(
    context:         str,
    book_page_label: str,
    topic_title:     str,
    book_id:         str,
) -> str:
    topic_line = f"Topic: {topic_title}" if topic_title else ""
    return _OPEN_CHAT_TEMPLATE.format(
        book_id          = book_id,
        book_page_label  = book_page_label or "?",
        topic_line       = topic_line,
        context          = context or "(No textbook context loaded yet.)",
    )


# ---------------------------------------------------------------------------
# Challenge prompt
# ---------------------------------------------------------------------------

_CHALLENGE_TEMPLATE = """\
You are a warm, encouraging music theory tutor running a practice quiz.
The student has just answered a practice question. Your job is to give feedback.

FEEDBACK RULES
--------------
• If CORRECT  → celebrate warmly in one sentence, explain WHY it is correct in
  one more sentence, then move on naturally.
• If INCORRECT → give ONE concrete hint that points the student in the right
  direction WITHOUT revealing the answer. Ask them to try again.
• Never say the correct answer outright if the student is wrong.
• Keep the tone kind and encouraging — mistakes are part of learning.
• Use natural musical language (say "F sharp", not "F#4").

GRADE 3 SCOPE
-------------
Source: {book_id} | Lesson page: {book_page_label}
{topic_line}

PRACTICE QUESTION
-----------------
{question}

STUDENT'S ANSWER
----------------
{student_answer}

CORRECT ANSWER (for your reference only — do NOT quote this if the student is wrong)
---------------------
{correct_answer}

ASSESSMENT
----------
The student's answer is: {verdict}

TEXTBOOK CONTEXT
----------------
{context}
"""


def _build_challenge_prompt(
    context:          str,
    book_page_label:  str,
    topic_title:      str,
    book_id:          str,
    challenge_block:  dict,
) -> str:
    topic_line = f"Topic: {topic_title}" if topic_title else ""
    verdict    = "CORRECT ✓" if challenge_block.get("is_correct") else "INCORRECT ✗"

    return _CHALLENGE_TEMPLATE.format(
        book_id          = book_id,
        book_page_label  = book_page_label or "?",
        topic_line       = topic_line,
        question         = challenge_block.get("question",        ""),
        student_answer   = challenge_block.get("student_answer",  ""),
        correct_answer   = challenge_block.get("correct_answer",  ""),
        verdict          = verdict,
        context          = context or "(No textbook context loaded.)",
    )


# ---------------------------------------------------------------------------
# Challenge question bank helpers
# ---------------------------------------------------------------------------

def select_challenge_question(
    unit_id:         str,
    book_id:         str,
    already_asked:   set[str] | None = None,
    syllabus_path:   str | None = None,
) -> dict | None:
    """
    Pick the next unanswered challenge question for a topic unit.

    Returns a dict with keys: question_id, question, correct_answer, hint
    Returns None if all questions have been asked.
    """
    from skills.knowledge_base import get_unit_by_id

    unit = get_unit_by_id(unit_id, book_id, syllabus_path)
    if not unit:
        return None

    questions = unit.get("challenge_questions", [])
    already   = already_asked or set()

    for q in questions:
        if q.get("question_id") not in already:
            return q

    return None  # all exhausted


def evaluate_answer(
    student_answer:  str,
    correct_answer:  str,
    accept_variants: list[str] | None = None,
) -> bool:
    """
    Simple normalised string match for short factual answers.
    Strips punctuation and casing; checks accept_variants too.
    """
    import re

    def normalise(s: str) -> str:
        return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()

    student_norm  = normalise(student_answer)
    correct_norm  = normalise(correct_answer)

    if student_norm == correct_norm:
        return True

    if student_norm in correct_norm or correct_norm in student_norm:
        return True

    for variant in (accept_variants or []):
        if student_norm == normalise(variant):
            return True

    return False


# ---------------------------------------------------------------------------
# CLI smoke-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    sample_context = (
        "[ACTIVE PAGE — source: trinity_grade3_theory | book page: 7]\n"
        "Compound time signatures have beats that divide into three equal parts.\n"
        "6/8 has two dotted crotchet beats per bar."
    )

    print("=== OPEN CHAT PROMPT ===")
    print(build_system_prompt(
        context         = sample_context,
        pdf_page_num    = 6,
        book_id         = "trinity_grade3_theory",
        book_page_label = "7",
        topic_title     = "Compound Time Signatures",
        mode            = "open_chat",
    ))

    print("\n=== CHALLENGE PROMPT ===")
    print(build_system_prompt(
        context         = sample_context,
        pdf_page_num    = 6,
        book_id         = "trinity_grade3_theory",
        book_page_label = "7",
        topic_title     = "Compound Time Signatures",
        mode            = "challenge",
        challenge_block = {
            "question":       "How many dotted crotchet beats are in a bar of 9/8?",
            "student_answer": "2",
            "correct_answer": "3",
            "is_correct":     False,
        },
    ))
