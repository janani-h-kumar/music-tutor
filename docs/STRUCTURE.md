# STRUCTURE.md — Drop-in Guide

How to merge the generated files into your existing
`C:\Workspace\trinity-music-tutor` project.

---

## 1. Files to create (new directories and files)

```
trinity-music-tutor/
│
├── tools/                          ← NEW directory
│   ├── __init__.py
│   ├── extract_page_text.py        ← replaces src/ingestion/extract_text.py
│   ├── convert_notation.py         ← replaces abstract_xml.py + music_rag_creator.py
│   │                                          + music_xml2dsl_converter.py  (3→1)
│   ├── render_osmd.py              ← replaces src/utils/mxl_to_osml_render.py
│   ├── llm_client.py               ← replaces core/engine_client.py
│   └── validate_coverage.py        ← NEW
│
├── skills/                         ← NEW directory
│   ├── __init__.py
│   ├── ingestion_pipeline.py       ← replaces src/ingestion/compile_vault.py
│   ├── knowledge_base.py           ← NEW (wraps config/syllabus_content.json)
│   ├── rag_retriever.py            ← replaces core/orchestrator.py
│   ├── prompt_builder.py           ← NEW (extracted from orchestrator)
│   └── progress_tracker.py        ← replaces stub in data/progress.json
│
├── config/
│   └── syllabus_content.json       ← REPLACE existing (now has all 20 units)
│
├── ui/                             ← NEW directory
│   ├── __init__.py
│   └── streamlit_app.py            ← replaces src/runtime/app.py
│
├── app.py                          ← REPLACE existing root app.py
└── requirements.txt                ← REPLACE existing
```

---

## 2. Files to KEEP unchanged

```
data/visual_assets/trinity_grade3_theory.pdf   ← source PDF
data/grade3_theory_mxl_extracted/              ← 55 MXL files from Audiveris
output/pages/page_001.png … page_062.png       ← PNG renders
docs/architecture.md
docs/music_dsl.md
docs/architectural_decisions.md
```

---

## 3. Files to ARCHIVE (no longer needed)

Move these to an `_archive/` folder rather than deleting them,
in case you need to reference the old logic:

```
src/ingestion/abstract_xml.py          → _archive/
src/ingestion/music_rag_creator.py     → _archive/
src/ingestion/music_xml2dsl_converter.py → _archive/
src/ingestion/compile_vault.py         → _archive/
src/ingestion/extract_text.py          → _archive/
src/utils/mxl_to_osml_render.py        → _archive/
src/runtime/app.py                     → _archive/
src/runtime/runtime_blueprint.md       → _archive/
core/orchestrator.py                   → _archive/
core/engine_client.py                  → _archive/
output/music_theory_rag.json           → _archive/
output/json/page1_q1.json             → _archive/
ingestion_verification.md              → _archive/
architectural_decisions.md             → move to docs/ if not already there
```

---

## 4. Step-by-step run order

### Step 1 — Install dependencies
```powershell
cd C:\Workspace\trinity-music-tutor
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Step 2 — Run ingestion (builds local_vault.json)
```powershell
python -m skills.ingestion_pipeline `
    --pdf  data/visual_assets/trinity_grade3_theory.pdf `
    --mxl  data/grade3_theory_mxl_extracted `
    --vault local_vault.json

# Verify coverage
python -m tools.validate_coverage local_vault.json
```

Expected output: 62 pages registered, ~42 with notation, coverage report printed.

### Step 3 — Test the terminal tutor
```powershell
# Local Ollama (must have Ollama running: ollama serve)
python app.py --page 6 --engine local

# Cloud Claude (must have ANTHROPIC_API_KEY set)
python app.py --page 6 --engine claude

# Quick smoke-test across 7 key pages
python app.py --smoke-test --engine local
```

### Step 4 — Launch the Streamlit UI
```powershell
streamlit run ui/streamlit_app.py
```

Opens at http://localhost:8501

---

## 5. Environment variables

| Variable           | Purpose                              | Default          |
|--------------------|--------------------------------------|------------------|
| `TUTOR_ENGINE`     | Default LLM backend (`local`/`claude`) | `local`        |
| `ANTHROPIC_API_KEY`| Required for Claude backend          | —                |
| `OLLAMA_MODEL`     | Ollama model name                    | `qwen2.5-vl:3b`  |
| `OLLAMA_HOST`      | Ollama server URL                    | `http://localhost:11434` |
| `CLAUDE_MODEL`     | Claude model name                    | `claude-sonnet-4-6` |

Create a `.env` file in the project root:
```
ANTHROPIC_API_KEY=sk-ant-...
TUTOR_ENGINE=local
OLLAMA_MODEL=qwen2.5-vl:3b
```

---

## 6. Adding a new grade book later

The whole pipeline is parameterised by `book_id` (derived from the PDF filename).
To add Grade 4:

1. Place the PDF at `data/visual_assets/trinity_grade4_theory.pdf`
2. Run Audiveris on the new PDF → place MXL files in
   `data/grade4_theory_mxl_extracted/`
3. Run ingestion — the new book gets its own key in `local_vault.json`:
   ```powershell
   python -m skills.ingestion_pipeline `
       --pdf  data/visual_assets/trinity_grade4_theory.pdf `
       --mxl  data/grade4_theory_mxl_extracted `
       --vault local_vault.json `
       --offset 1
   ```
4. Add a new `"trinity_grade4_theory"` block to `config/syllabus_content.json`
5. Change `BOOK_ID` in `ui/streamlit_app.py` or add a grade selector to the sidebar

All RAG content stays traceable to its source PDF via `source_book_id` on every
vault entry and every DSL chunk.

---

## 7. Key design contracts

| Contract | Detail |
|---|---|
| **Book ID** | Derived from PDF filename stem: `trinity_grade3_theory.pdf` → `trinity_grade3_theory` |
| **MXL naming** | `<pdf_stem>_page_<N>.mxl` where N = 1-indexed PDF page number |
| **PNG naming** | `output/pages/page_<NNN>.png` where NNN = zero-padded PDF page number |
| **Book page label** | `pdf_page_num + book_page_offset` (Grade 3 offset = 1) |
| **Vault key** | `vault["books"][book_id]["pages"][str(pdf_page_num)]` |
| **Source traceability** | Every vault entry has `source_book_id`, `source_pdf`, `pdf_page_num`, `book_page_label` |
| **Syllabus key** | `syllabus["books"][book_id]["units"]` — units reference `pdf_pages` (list of ints) |
