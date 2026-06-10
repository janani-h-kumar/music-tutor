"""
skills/progress_tracker.py
---------------------------
Skill: reads and writes student progress, keyed by book_id and topic unit.

Progress states per topic
--------------------------
  "not_started"  — never visited
  "in_progress"  — visited but mastery below threshold
  "mastered"     — ≥80% correct on ≥3 challenge attempts

All progress is tied to a book_id so adding new grade books automatically
creates isolated progress namespaces for each book.

File format (data/progress.json)
---------------------------------
{
  "student": "default",
  "books": {
    "trinity_grade3_theory": {
      "topics": {
        "G3-U01": {
          "state":    "in_progress",
          "attempts": [
            {"question_id": "G3-U01-Q1", "correct": true,  "ts": "..."},
            {"question_id": "G3-U01-Q2", "correct": false, "ts": "..."}
          ],
          "last_visited_page": 6,
          "last_visited_ts":   "..."
        }
      }
    }
  }
}
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


_DEFAULT_PROGRESS_PATH  = Path("data") / "progress.json"
_MASTERY_THRESHOLD      = 0.80   # 80% correct
_MASTERY_MIN_ATTEMPTS   = 3      # at least 3 attempts required


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class ProgressTracker:
    """
    Stateful progress manager for a single student session.

    Usage
    -----
        tracker = ProgressTracker(book_id="trinity_grade3_theory")
        tracker.record_page_visit(pdf_page_num=6)
        tracker.record_attempt("G3-U03", "G3-U03-Q1", correct=True)
        score = tracker.get_mastery_score("G3-U03")
        state = tracker.get_topic_state("G3-U03")
    """

    def __init__(
        self,
        book_id:       str,
        progress_path: str | Path | None = None,
        student:       str = "default",
    ) -> None:
        self.book_id       = book_id
        self.progress_path = Path(progress_path or _DEFAULT_PROGRESS_PATH)
        self.student       = student
        self._data         = self._load()

    # --- Reading ---

    def get_topic_state(self, unit_id: str) -> str:
        """Return "not_started", "in_progress", or "mastered"."""
        topic = self._topic(unit_id)
        return topic.get("state", "not_started")

    def get_mastery_score(self, unit_id: str) -> float:
        """Return fraction of correct challenge attempts (0.0–1.0)."""
        attempts = self._topic(unit_id).get("attempts", [])
        if not attempts:
            return 0.0
        return sum(1 for a in attempts if a.get("correct", False)) / len(attempts)

    def get_attempt_count(self, unit_id: str) -> int:
        return len(self._topic(unit_id).get("attempts", []))

    def is_mastered(self, unit_id: str) -> bool:
        return (
            self.get_mastery_score(unit_id) >= _MASTERY_THRESHOLD
            and self.get_attempt_count(unit_id) >= _MASTERY_MIN_ATTEMPTS
        )

    def get_asked_question_ids(self, unit_id: str) -> set[str]:
        """Return set of question_ids the student has already seen."""
        return {
            a["question_id"]
            for a in self._topic(unit_id).get("attempts", [])
        }

    def get_book_summary(self) -> dict:
        """Return {unit_id: state} for all topics in the current book."""
        topics = self._book().get("topics", {})
        return {uid: t.get("state", "not_started") for uid, t in topics.items()}

    def get_overall_progress_pct(self) -> float:
        """Fraction of topics in mastered state."""
        topics = self._book().get("topics", {})
        if not topics:
            return 0.0
        mastered = sum(
            1 for t in topics.values() if t.get("state") == "mastered"
        )
        return mastered / len(topics)

    # --- Writing ---

    def record_page_visit(self, pdf_page_num: int, unit_ids: list[str] | None = None) -> None:
        """Record that the student visited a page (and optionally which topics)."""
        for uid in (unit_ids or []):
            topic = self._topic(uid)
            if topic.get("state", "not_started") == "not_started":
                topic["state"] = "in_progress"
            topic["last_visited_page"] = pdf_page_num
            topic["last_visited_ts"]   = _now()
        self._save()

    def record_attempt(
        self,
        unit_id:     str,
        question_id: str,
        correct:     bool,
    ) -> None:
        """Record one challenge question attempt and update mastery state."""
        topic = self._topic(unit_id)

        topic.setdefault("attempts", []).append({
            "question_id": question_id,
            "correct":     correct,
            "ts":          _now(),
        })

        # Update state
        score   = self.get_mastery_score(unit_id)
        n_att   = self.get_attempt_count(unit_id)

        if score >= _MASTERY_THRESHOLD and n_att >= _MASTERY_MIN_ATTEMPTS:
            topic["state"] = "mastered"
        else:
            topic["state"] = "in_progress"

        self._save()

    def reset_topic(self, unit_id: str) -> None:
        """Clear all attempts for a topic (for retesting)."""
        book_topics = self._book().setdefault("topics", {})
        book_topics[unit_id] = {"state": "not_started", "attempts": []}
        self._save()

    # --- Internal helpers ---

    def _book(self) -> dict:
        return (
            self._data
            .setdefault("books", {})
            .setdefault(self.book_id, {"topics": {}})
        )

    def _topic(self, unit_id: str) -> dict:
        return (
            self._book()
            .setdefault("topics", {})
            .setdefault(unit_id, {"state": "not_started", "attempts": []})
        )

    def _load(self) -> dict:
        if self.progress_path.exists():
            with self.progress_path.open(encoding="utf-8") as fh:
                return json.load(fh)
        return {"student": self.student, "books": {}}

    def _save(self) -> None:
        self.progress_path.parent.mkdir(parents=True, exist_ok=True)
        with self.progress_path.open("w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Convenience functions (stateless, for one-shot use)
# ---------------------------------------------------------------------------

def load_progress(book_id: str, progress_path: str | Path | None = None) -> dict:
    """Return the raw progress dict for one book."""
    tracker = ProgressTracker(book_id=book_id, progress_path=progress_path)
    return tracker._data.get("books", {}).get(book_id, {})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    book = sys.argv[1] if len(sys.argv) > 1 else "trinity_grade3_theory"

    tracker = ProgressTracker(book_id=book)

    # Demo usage
    tracker.record_page_visit(pdf_page_num=6, unit_ids=["G3-U03"])
    tracker.record_attempt("G3-U03", "G3-U03-Q1", correct=True)
    tracker.record_attempt("G3-U03", "G3-U03-Q2", correct=True)
    tracker.record_attempt("G3-U03", "G3-U03-Q3", correct=False)

    print(f"State:   {tracker.get_topic_state('G3-U03')}")
    print(f"Score:   {tracker.get_mastery_score('G3-U03'):.0%}")
    print(f"Mastered: {tracker.is_mastered('G3-U03')}")
    print(f"Overall: {tracker.get_overall_progress_pct():.0%}")
