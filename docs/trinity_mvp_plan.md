# Trinity Music Tutor — Architecture Audit & MVP Plan
> Based on full codebase review + Trinity Grade 3 Theory workbook (63 pages)

---

## 1. What I Read

### The Codebase

| File | Purpose |
|---|---|
| `app.py` (root) | Terminal CLI harness — main loop, challenge invocation, history buffer |
| `core/orchestrator.py` | RAG retrieval over `rag_context.json` + system prompt assembly |
| `core/engine_client.py` | LLM backend switcher — Ollama or Claude API with vision support |
| `src/ingestion/extract_text.py` | PDF page → markdown text via PyMuPDF |
| `src/ingestion/abstract_xml.py` | MusicXML → compact JSON notation (music21) |
| `src/ingestion/compile_vault.py` | Runs extract_text + abstract_xml → `local_vault.json` |
| `src/ingestion/music_rag_creator.py` | MXL → YAML-format DSL dict (music21, second converter) |
| `src/ingestion/music_xml2dsl_converter.py` | MXL → text-line DSL format (music21, third converter) |
| `src/utils/mxl_to_osml_render.py` | MXL → self-contained OSMD HTML file |
| `src/runtime/app.py` | Streamlit dual-column UI (blueprint state — not wired to orchestrator) |
| `src/runtime/runtime_blueprint.md` | Prose spec for Phase 2 runtime (not yet implemented as code) |
| `config/syllabus_content.json` | One unit only — Ledger Lines. 18 other topics are missing. |
| `local_vault.json` | One page stub with placeholder text |
| `data/progress.json` | Student "Sid" progress stub — not connected to orchestrator |
| `data/grade3_theory_mxl_extracted/` | 55 MXL files extracted via Audiveris |
| `output/music_theory_rag.json` | One hand-coded RAG chunk — demo artefact |

### The Book (63 pages, 19 topic chapters + exam section)

| Book Pages | Topic |
|---|---|
| 2–3 | New notes for Grade 3 — treble & bass clef |
| 4–6 | Note values and rests — semiquavers, dotted quavers |
| 7–8 | Compound time signatures (6/8, 9/8, 12/8) |
| 9–11 | Grouping notes in 6/8, 9/8, 12/8 |
| 12–13 | Grouping rests in 6/8, 9/8, 12/8 |
| 14 | Writing your own tunes to a given rhythm |
| 15 | Anacrusis |
| 16–17 | Quaver triplets |
| 18 | Grouping quaver triplet rests |
| 19 | The melodic minor scale |
| 20 | The circle of 5ths |
| 21 | More about new keys — D major & B♭ major |
| 22 | Labelling scales |
| 23–25 | Second inversions of tonic triads & Arpeggios |
| 26 | Broken chords |
| 27–28 | Working out the key of a piece |
| 29–30 | Intervals — major & minor 6ths and 7ths |
| 31–32 | Real and tonal sequences |
| 33–34 | Dominant triads in major keys |
| 35–36 | Dominant triads in minor keys |
| 37 | Chord progression |
| 38–39 | Similar motion |
| 40–42 | Contrary motion & Writing a bass line |
| 43–46 | Writing a tune |
| 47–48 | 4-part chords |
| 48–50 | Perfect cadences |
| 49–50 | Transposing tunes up/down an octave |
| 51 | Musical words and symbols |
| 52–57 | Analysis (3 worked pieces) |
| 58–63 | Sample examination paper + Reference (instrument/voice ranges) |

---

## 2. Critical Problems Found in the Current Code

Before the plan, these are the blockers that must be fixed:

1. **Three competing notation converters doing the same job.** `abstract_xml.py`, `music_rag_creator.py`, and `music_xml2dsl_converter.py` all parse MXL via music21 into different output formats. None is complete enough alone. They need to be merged into one canonical tool.

2. **`compile_vault.py` hardcoded to pages 1–5 and the wrong path.** It looks for `data/raw_inputs/page_N.musicxml` but the actual files are in `data/grade3_theory_mxl_extracted/trinity_grade3_theory_page_N.mxl`. Nothing will run as-is.

3. **`src/runtime/app.py` (Streamlit) is disconnected.** It imports `from orchestrator import get_tutor_response` — a function that doesn't exist in the codebase yet. It's a blueprint, not runnable code.

4. **`core/orchestrator.py` looks for `data/rag_context.json`** — a file that doesn't exist. The vault is called `local_vault.json`. The orchestrator will silently fail and return empty context every time.

5. **`config/syllabus_content.json` covers 1 of 19 topics.** The tutor has no structured knowledge of compound time, melodic minor, intervals, cadences, or any of the other 18 chapters.

6. **`data/progress.json` is an island.** No code in the orchestrator or app reads or writes to it beyond the stub. The "challenge" system in `app.py` hardcodes `q1` and can only serve one question.

7. **`yaml` is imported in `music_rag_creator.py` but not in `requirements.txt`.** This will crash on any fresh environment.

---

## 3. What Should Be Tools

In this project, **a Tool** is an atomic, stateless, single-responsibility Python function. It takes well-defined inputs, does one thing, and returns a clean output. Tools are the building blocks that Skills and the runtime orchestrate.

### Tool 1 — `tools/extract_page_text.py`
**Wraps:** `src/ingestion/extract_text.py`  
**Signature:** `extract_page_text(pdf_path: str, page_num: int) -> str`  
**Does:** Opens the PDF, pulls one page's text, strips noise, returns clean markdown.  
**Status:** Already written. Move it, rename to `tools/`, add basic error handling for pages with no extractable text (diagrams-only pages like p8, p17 render nothing useful from PyMuPDF — those should return an empty string, not crash).  
**Keep as-is:** Yes, this is a clean, well-scoped function.

---

### Tool 2 — `tools/convert_notation.py` *(CONSOLIDATION TARGET)*
**Replaces:** `abstract_xml.py` + `music_rag_creator.py` + `music_xml2dsl_converter.py`  
**Signature:** `convert_notation(mxl_path: str, output_format: str = "dsl") -> dict | str`  
**Does:** Parses an MXL file with music21 and returns either:
- `"json"` — the compact JSON abstract (clef, key, time, measure_sequence) for injecting into LLM context
- `"dsl"` — the human-readable MT-DSL text format for RAG chunking
- `"raw_xml"` — the expanded MusicXML string for OSMD rendering  

**Why consolidate:** All three files do the same music21 parsing. The differences are purely output format. Having one parser + format flag eliminates the triple-maintenance burden. The `dsl` format from `music_xml2dsl_converter.py` is the most LLM-readable; the `json` format from `abstract_xml.py` is best for the vault. Both outputs are needed.

---

### Tool 3 — `tools/render_osmd.py`
**Wraps:** `src/utils/mxl_to_osml_render.py`  
**Signature:** `render_osmd_html(mxl_path: str, title: str = "") -> str`  
**Does:** Converts MXL → embedded OSMD HTML string for injection into Streamlit's `components.html()`.  
**Status:** Core logic is written and correct. The HTML template is good. Needs one fix: the `mxl_to_musicxml_string()` function returns a **file path** (not a string) when music21 writes to a temp file — the caller then reads that file. This is confusing. The tool should handle this internally and return a clean HTML string.

---

### Tool 4 — `tools/llm_client.py`
**Wraps:** `core/engine_client.py`  
**Signature:** `generate_response(system_prompt: str, user_message: str, image_path: str = None) -> str`  
**Does:** Routes LLM calls to either local Ollama (`qwen2.5:3b`) or Claude API depending on the mode flag.  
**Status:** Well-written. The dual-backend abstraction is clean. Minor fix needed: the Claude call uses `claude-3-5-sonnet-latest` — for the MVP this should be `claude-sonnet-4-6` or similar; parameterise the model name from a config rather than hardcoding it.

---

### Tool 5 (New) — `tools/validate_page_coverage.py`
**Signature:** `validate_coverage(vault_path: str, total_pages: int = 63) -> dict`  
**Does:** Scans `local_vault.json` and reports which pages have text, notation, or both, which are missing. Outputs a coverage report.  
**Why needed:** With 55 MXL files but 63 book pages, some pages have no MXL (e.g., diagram-heavy pages like the circle of 5ths p20, or text-only reference pages 62–63). The ingestion pipeline needs to know what to skip vs. flag as image-only.

---

## 4. What Should Be Skills

A **Skill** in this project is a reusable, higher-level workflow that orchestrates one or more Tools to accomplish a composed goal. Skills have state or configuration awareness that individual tools don't.

### Skill 1 — `skills/ingestion_pipeline.py`
**Promotes:** `src/ingestion/compile_vault.py`  
**Function:** `run_full_ingestion(pdf_path: str, mxl_dir: str, output_vault: str, pages: list = None)`  
**What it does:**
1. Iterates all 63 book pages (or a specified subset)
2. Calls `extract_page_text(pdf_path, page_num)` for the text layer
3. Looks for a matching MXL in `mxl_dir` (handles the naming pattern `trinity_grade3_theory_page_N.mxl`)
4. If MXL found: calls `convert_notation(mxl_path, "json")` for LLM abstract + `convert_notation(mxl_path, "raw_xml")` for OSMD
5. If no MXL: marks the page as `notation_source: "image_only"` (these pages will serve the PNG from `output/pages/`)
6. Writes the complete `local_vault.json`

**Fix from current `compile_vault.py`:** The path bug, the 5-page limit, and the missing MXL naming mismatch are all resolved here.

---

### Skill 2 — `skills/knowledge_base.py`
**Promotes:** `config/syllabus_content.json` into a Python module  
**Function:** `get_topic_context(topic_id: str) -> dict` and `get_topics_for_page(page_num: int) -> list`  
**What it does:** Maps book pages to syllabus topics with structured theory rules, common misconceptions, memory anchors, and teaching tips.

This is the most labour-intensive part of the MVP but it's the soul of the tutor. The `syllabus_content.json` needs 18 more topic blocks beyond Ledger Lines, one per chapter. Each block follows the existing schema:
```json
{
  "unit_id": "G3-U3",
  "unit_title": "Compound Time Signatures",
  "pages": [7, 8],
  "learning_objectives": [...],
  "core_rules": [...],
  "memory_anchors": [...],
  "common_misconceptions": [...],
  "teaching_tips": [...]
}
```
The skill layer loads this JSON and exposes clean lookup functions so the orchestrator doesn't have to parse JSON directly.

---

### Skill 3 — `skills/rag_retriever.py`
**Promotes and fixes:** `core/orchestrator.py`  
**Function:** `retrieve_context(query: str, active_page: int, vault_path: str, top_k: int = 2) -> str`  
**What it does:**
1. Loads `local_vault.json` and `syllabus_content.json`
2. Gets the DSL notation abstract for the active page(s)
3. Runs keyword-scored retrieval across all chunks (current keyword approach is fine for MVP — no vector embeddings needed yet)
4. Combines: page text + notation abstract + topic rules from syllabus
5. Returns a single formatted context string ready for the system prompt

**Fix from current `orchestrator.py`:** Points to the correct `local_vault.json` (not `rag_context.json`). Also adds the syllabus knowledge layer so the tutor knows theory rules even when the RAG text is thin.

---

### Skill 4 — `skills/prompt_builder.py`
**Extracts from:** `core/orchestrator.py` `compile_system_prompt()` method  
**Function:** `build_system_prompt(context: str, active_page: int, topic: str, is_challenge_mode: bool = False) -> str`  
**What it does:** Assembles the final system prompt using structured sections:
- Identity block (warm music tutor persona)
- Grade 3 scope guardrail (no Grade 4/5 concepts)
- Verified textbook context injection
- Challenge-mode vs free-chat mode switching
- Child-appropriate language rules (no raw DSL keys, no JSON, no "PITCH=F#4" talk — say "F sharp in octave 4")

This is currently embedded in `orchestrator.py` as one big f-string. Extracting it makes it testable and easy to iterate independently of the retrieval logic.

---

### Skill 5 — `skills/progress_tracker.py`
**Replaces:** the stub `data/progress.json` + disconnected logic in `app.py`  
**Functions:** `load_progress(path: str) -> dict`, `mark_topic_complete(topic_id: str)`, `record_attempt(question_id: str, correct: bool)`, `get_mastery_score(topic_id: str) -> float`  
**What it does:** Reads and writes `progress.json` as a proper state machine. Topics move through `not_started → in_progress → mastered` based on attempt history. The orchestrator queries this to decide whether to offer a challenge, review, or advance.

---

## 5. Entry Points (Neither Tools Nor Skills)

These are the user-facing applications that wire everything together:

### `app.py` (Terminal) — Keep for dev/testing
Fix it to use the refactored Skill 3 (rag_retriever) and Skill 5 (progress_tracker). Good for rapid testing without Streamlit overhead.

### `ui/streamlit_app.py` (Main MVP UI)
**Replaces:** `src/runtime/app.py` (currently unrunnable)  
This is the end product. Details in Section 7.

---

## 6. Recommended Project Structure (Post-Refactor)

```
trinity-music-tutor/
│
├── tools/                          ← Atomic, stateless functions
│   ├── extract_page_text.py        ← PDF → markdown (from extract_text.py)
│   ├── convert_notation.py         ← MXL → JSON/DSL/raw_xml (CONSOLIDATES 3 files)
│   ├── render_osmd.py              ← MXL → OSMD HTML (from mxl_to_osml_render.py)
│   ├── llm_client.py               ← LLM API (from engine_client.py)
│   └── validate_coverage.py        ← NEW: vault coverage checker
│
├── skills/                         ← Composed workflows
│   ├── ingestion_pipeline.py       ← Full PDF+MXL → vault.json (from compile_vault.py)
│   ├── knowledge_base.py           ← Syllabus topics loader (from syllabus_content.json)
│   ├── rag_retriever.py            ← Context retrieval (from orchestrator.py)
│   ├── prompt_builder.py           ← System prompt assembly (extracted from orchestrator.py)
│   └── progress_tracker.py        ← Student progress R/W (replaces progress.json stub)
│
├── config/
│   └── syllabus_content.json       ← EXPAND: 1 topic → 19 topics (all Grade 3 chapters)
│
├── data/
│   ├── local_vault.json            ← REBUILD: all 63 pages (runs after ingestion)
│   ├── progress.json               ← Student progress state
│   └── grade3_theory_mxl_extracted/   ← 55 MXL files (already present)
│
├── output/
│   └── pages/                      ← PNG renders of all 63 pages (already present)
│
├── ui/
│   └── streamlit_app.py            ← Main MVP UI (replaces src/runtime/app.py)
│
├── app.py                          ← Terminal harness (keep, fix imports)
├── requirements.txt                ← ADD: pyyaml; UPDATE: model name config
└── docs/
    ├── architecture.md
    ├── music_dsl.md
    └── architectural_decisions.md
```

**Files to DELETE or archive:**
- `src/ingestion/abstract_xml.py` → absorbed into `tools/convert_notation.py`
- `src/ingestion/music_rag_creator.py` → absorbed into `tools/convert_notation.py`
- `src/ingestion/music_xml2dsl_converter.py` → absorbed into `tools/convert_notation.py`
- `src/runtime/runtime_blueprint.md` → its intent is now actual code
- `src/runtime/app.py` → replaced by `ui/streamlit_app.py`
- `output/music_theory_rag.json` → superseded by `local_vault.json`
- `output/json/page1_q1.json` → format folded into vault schema

---

## 7. Elaborate MVP Plan — Grade 3 Book Only

### Sprint 1: Consolidate & Fix Ingestion (3–4 days)
*Goal: `local_vault.json` with all 63 pages populated and correct.*

**1.1 Create `tools/convert_notation.py`**

Merge the three converters. The canonical logic:
- Parse with music21 (one parse per file, shared across formats)
- Output `json`: clef, key_sig, time_sig, measure array with pitch + duration + accidentals
- Output `dsl`: MT-DSL text format (BAR/NOTE blocks) for RAG chunks
- Output `raw_xml`: write to temp file, read back as string, return for OSMD

Key fix vs current `abstract_xml.py`: it strips accidentals from note pitches. E.g., it returns `{"pitch": "F6"}` but doesn't record that the key is G major so F is implicitly F#. The `dsl` output handles this correctly via the ACCIDENTALS rule in the DSL spec. The JSON output must include accidental flags on individual notes so the LLM doesn't confuse F natural and F# when the student asks "what note is this?"

**1.2 Fix `tools/extract_page_text.py`**

Add a guard: pages that are diagram-heavy (the book's "Did you know?" sidebars and musical examples only) return thin or empty text from PyMuPDF since the meaningful content is visual. Flag these pages with `text_quality: "sparse"` in the vault so the orchestrator knows to rely on the MXL abstract instead.

Known sparse-text pages from the PDF inspection: 8, 9, 10, 11, 12, 13, 17, 22, 24, 25, 29, 30, 32, 34, 36, 40, 41, 43, 44, 45, 58, 59, 60.

**1.3 Build `skills/ingestion_pipeline.py`**

The page → MXL filename mapping:
```python
# The MXL files are named: trinity_grade3_theory_page_N.mxl
# Available: pages 1,2,5,9,10,12,13,16,17,18,20,21,23,24,25,27,30,31,32,33,
#            34,35,36,37,38,39,40,41,42,43,44,45,47,48,49,51,53,55,57,58,59,60
# NOT available (no MXL): 3,4,6,7,8,11,14,15,19,22,26,28,29,46,50,52,54,56,61,62,63
# For these: serve PNG from output/pages/ and use text-only context
```

For pages without MXL: vault entry still gets `markdown_content` + `page_png_path` but `llm_notation_abstract` is `null` and `raw_musicxml_presentation_string` is `null`.

**1.4 Expand `config/syllabus_content.json`**

Add the remaining 18 topic blocks. Priority order for the MVP (by exam weight):
1. Compound time signatures (6/8, 9/8, 12/8) — high frequency in exam
2. Scales — melodic minor, D major, B♭ major
3. Intervals — major/minor 6th and 7th
4. Tonic triads — second inversion
5. Dominant triads — major and minor keys
6. Perfect cadences
7. Keys — working out key from a piece
8. Sequences — real vs tonal
9. Transposition — octave up/down
10. Musical words and symbols (the vocabulary list on p51)
11. 4-part chords (SATB)
12. Anacrusis
13. Quaver triplets
14. Arpeggios
15. Broken chords
16. Writing a bass line
17. Writing a tune
18. Analysis (this is assessed from worked examples, not rules)

**1.5 Run and validate**

```bash
python -m skills.ingestion_pipeline
python -m tools.validate_coverage
```

Expected output: 63 vault entries, ~55 with notation, ~8 text-only, coverage report.

---

### Sprint 2: Fix the Runtime Core (3 days)
*Goal: A working CLI tutor that correctly answers questions about any page.*

**2.1 Build `skills/rag_retriever.py`**

The retrieval chain for each student message:
```
student_query + active_page
    → load vault[page]["markdown_content"] + vault[page]["llm_notation_abstract_dsl"]
    → load syllabus_content topics for this page
    → keyword-score all vault chunks against query
    → return top_k=2 supporting chunks + full active-page context
```

The orchestrator in its current form uses keyword counting, which is fine for an MVP. Do not add vector embeddings yet — they add infrastructure complexity without meaningful accuracy gain at this scale (63 pages is tiny).

**2.2 Build `skills/prompt_builder.py`**

Two prompt modes:

**Mode A — Open Chat:**
```
You are a warm, encouraging music theory tutor for a student preparing for Trinity Grade 3.
You have access to the current lesson page (below) and the Grade 3 rules (below).
Speak in simple language. Never show raw code, JSON, or notation tokens.
Say "F sharp in octave 4" not "PITCH=F#4". Say "a quaver rest" not "REST: DURATION=eighth".
Keep answers to 2–3 sentences. End with a natural follow-up question.

CURRENT PAGE CONTENT:
{page_text}

NOTATION ON THIS PAGE:
{dsl_abstract}

GRADE 3 THEORY RULES:
{syllabus_rules}

TEXTBOOK REFERENCES:
{rag_chunks}
```

**Mode B — Challenge Mode:**
```
[Mode A prompt above, plus:]

ACTIVE QUESTION: {question_text}
STUDENT'S ANSWER: {student_answer}
CORRECT ANSWER: {correct_answer}
IS CORRECT: {True/False}

If correct: celebrate warmly, explain why it's right in one sentence, then ask the next question.
If incorrect: give one concrete hint. Do not reveal the answer. Ask them to try again.
```

**2.3 Build `skills/progress_tracker.py`**

Simple JSON state machine:
```python
STATES = ["not_started", "in_progress", "mastered"]
MASTERY_THRESHOLD = 0.8  # 80% correct on challenge questions

def record_attempt(topic_id, question_id, correct):
    ...  # write to progress.json

def get_mastery_score(topic_id):
    attempts = progress[topic_id]["attempts"]
    if not attempts: return 0.0
    return sum(1 for a in attempts if a["correct"]) / len(attempts)

def should_advance(topic_id):
    return get_mastery_score(topic_id) >= MASTERY_THRESHOLD and len(attempts) >= 3
```

**2.4 Update `app.py`**

Swap the import chain:
```python
# OLD (broken):
from core.orchestrator import TutorOrchestrator
from core.engine_client import EngineClient

# NEW:
from skills.rag_retriever import retrieve_context
from skills.prompt_builder import build_system_prompt
from skills.progress_tracker import ProgressTracker
from tools.llm_client import LLMClient
```

The terminal app stays as a dev harness. Test every topic by manually typing page-specific questions.

---

### Sprint 3: Streamlit UI (2–3 days)
*Goal: A working dual-column tutoring interface navigating all 63 pages.*

**`ui/streamlit_app.py` — Full spec:**

```python
# Layout
st.set_page_config(layout="wide", page_title="Trinity Grade 3 — Music Theory Tutor")
left_col, right_col = st.columns([1.1, 0.9])  # Slightly wider lesson panel
```

**Left column — Lesson Panel:**

1. **Page selector** — dropdown with topic labels, not bare numbers:
   ```
   Page 2: New Notes — Treble Clef
   Page 3: New Notes — Bass Clef
   Page 4–5: Note Values & Rests
   ...
   Page 58–63: Sample Examination Paper
   ```

2. **Lesson content display:**
   - If page has `markdown_content`: render with `st.markdown()`
   - If page has `raw_musicxml_presentation_string`: render OSMD notation panel via `components.html()`. Pin OSMD to `@1.8.5` (current working version in `mxl_to_osml_render.py`). Fix the broken CDN URL in the current Streamlit app (it has a markdown-linkified URL that breaks the `<script>` tag).
   - If page is notation-only (no good text): show the PNG from `output/pages/page_NNN.png` using `st.image()` as a fallback

3. **Progress bar** — small `st.progress()` bar at the top of left col showing mastery % for the current chapter

**Right column — Chat Panel:**

1. Standard `st.chat_message()` loop over `st.session_state.messages`
2. `st.chat_input()` — the student's entry point
3. On each message:
   - Call `retrieve_context(query, active_page, vault_path)`
   - Call `build_system_prompt(context, active_page, topic)`
   - Call `llm_client.generate_response(system, prompt)`
   - Append to message history
4. **Challenge button** — `st.button("🎯 Give me a practice question!")` that triggers challenge mode
5. **Model switcher** in `st.sidebar`: `st.radio("Engine", ["Local (Ollama)", "Cloud (Claude)"])`

**Session state keys:**
```python
st.session_state.messages = []       # chat history
st.session_state.active_page = 2     # current book page (default to first content page)
st.session_state.challenge_mode = False
st.session_state.current_question = None
st.session_state.engine = "local"
```

---

### Sprint 4: Chapter-by-Chapter Validation (2 days)
*Goal: Verify the tutor gives correct answers for representative questions from each chapter.*

Build a lightweight test script `tests/topic_smoke_test.py`:
```python
TEST_CASES = [
    (7, "What does 6/8 mean?", "compound"),
    (19, "What is different about the melodic minor going up vs down?", "6th and 7th"),
    (20, "How many sharps does D major have?", "two"),
    (29, "What is the difference between a major 6th and a minor 6th?", "semitone"),
    (33, "What Roman numeral labels the dominant triad?", "V"),
    (48, "What is a perfect cadence?", "V to I"),
    (51, "What does Vivo mean?", "lively"),
]
# For each: run retrieve_context + build_system_prompt + call LLM, check answer contains keyword
```

This is not unit testing — it's smoke testing whether the RAG is surfacing the right material. Failures pinpoint where `syllabus_content.json` is thin or where the MXL abstract is misleading the model.

---

## 8. What the MVP Deliberately Does NOT Include

These are explicitly deferred per the ADRs and MVP scope:

- **Audio:** No Whisper STT, no TTS. Text-only interaction. (ADR 5)
- **Multi-page context:** Page-bounded session window enforced. (ADR 4)
- **Vector embeddings / semantic search:** Keyword scoring is sufficient for 63 pages.
- **User accounts / login:** Single student (Sid), single `progress.json`.
- **Question generation AI:** All challenge questions are hand-authored in `syllabus_content.json`. No LLM-generated quizzes in MVP — too unreliable for exam prep.
- **Audiveris re-run:** The 55 MXL files are treated as the final OMR output. No new OMR runs in the MVP pipeline.
- **Grades 1, 2, or 4+:** Out of scope. Grade 3 only.

---

## 9. Definition of MVP Done

The MVP is complete when:

- [ ] `python -m skills.ingestion_pipeline` runs without errors and produces `local_vault.json` with 63 entries
- [ ] `python -m tools.validate_coverage` reports ≥ 50 pages with notation + text
- [ ] `python app.py --model local` correctly answers "what time signature is 6/8?" with a child-appropriate explanation
- [ ] `python app.py --model claude` does the same via Claude API
- [ ] `streamlit run ui/streamlit_app.py` launches, OSMD renders at least one page of notation correctly
- [ ] Page navigation covers all 63 book pages with no crash
- [ ] The topic smoke tests pass for at least 15 of 20 test cases
- [ ] A student can: navigate to any chapter, ask a free-form question, get a correct 2–3 sentence answer, then request a challenge question and receive feedback on their attempt

---

## 10. Immediate Next Steps (Priority Order)

1. **Create `tools/convert_notation.py`** — Merge the three converters. Test on 5 sample MXL files.
2. **Fix `skills/ingestion_pipeline.py`** — Correct paths, run for all 63 pages.
3. **Expand `config/syllabus_content.json`** — Add all 18 missing topic blocks. This is content work, not code work. Highest leverage item.
4. **Fix `skills/rag_retriever.py`** — Point to correct vault path, add syllabus layer.
5. **Fix `ui/streamlit_app.py`** — The CDN URL bug and the missing `get_tutor_response` import are both one-line fixes once the retriever is wired.
6. **Run smoke tests** — Iterate on system prompt and RAG tuning until results are satisfactory.
