# RUNBOOK.md
# Trinity Music Theory Tutor — How to Run

This document covers everything needed to go from a fresh clone to a
running tutor session. Follow the sections in order on first setup.

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11+ | [python.org](https://www.python.org/downloads/) |
| Ollama | Latest | [ollama.com](https://ollama.com) — for local LLM |
| Git | Any | To clone the repo |

---

## 1. First-Time Environment Setup

Run these commands once after cloning. You do not need to repeat them
unless you recreate the virtual environment.

```powershell
# Clone and enter the project
git clone <your-repo-url>
cd trinity-music-tutor

# Create and activate the virtual environment
python -m venv venv
venv\Scripts\activate

# Install all dependencies AND register the project packages
# (the -e . line in requirements.txt makes tools/, skills/, ui/ importable)
pip install -r requirements.txt
```

Verify the install worked:
```powershell
pip show trinity-music-tutor
# Should print: Name: trinity-music-tutor, Location: C:\Workspace\trinity-music-tutor
```

---

## 2. Pull the Local LLM Model

Do this once. Ollama must be installed first.

```powershell
# Start Ollama (leave this running in a separate terminal)
ollama serve

# In another terminal — pull the model
ollama pull qwen2.5:3b
```

Verify:
```powershell
ollama list
# Should show qwen2.5:3b in the list
```

---

## 3. Environment Variables

Create a `.env` file in the project root (already in `.gitignore`):

```
# .env
TUTOR_ENGINE=local
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_HOST=http://localhost:11434

# Only needed for cloud (Claude) mode
ANTHROPIC_API_KEY=sk-ant-...
```

The app reads these automatically via `python-dotenv`.
If you prefer not to use a `.env` file, export them in your terminal session:

```powershell
$env:TUTOR_ENGINE = "local"
$env:OLLAMA_MODEL = "qwen2.5:3b"
```

---

## 4. Ingestion Flow

Ingestion converts the source PDF and extracted MXL notation files into
`local_vault.json` — the knowledge base the tutor reads from at runtime.

**Run once after first setup, and again whenever:**
- You add a new grade book
- You re-extract MXL files with Audiveris
- You want to force a full rebuild with `--overwrite`

### 4.1 Check your source files are in place

```
data/
  visual_assets/
    trinity_grade3_theory.pdf        ← source PDF
  grade3_theory_mxl_extracted/
    trinity_grade3_theory_page_1.mxl
    trinity_grade3_theory_page_2.mxl
    ...                              ← ~55 MXL files from Audiveris
output/
  pages/
    page_001.png
    page_002.png
    ...                              ← 62 PNG renders of each page
```

### 4.2 Run ingestion

```powershell
# Make sure venv is active
venv\Scripts\activate

python -m skills.ingestion_pipeline `
    --pdf    data/visual_assets/trinity_grade3_theory.pdf `
    --mxl    data/grade3_theory_mxl_extracted `
    --vault  local_vault.json `
    --offset 1
```

**What each argument means:**

| Argument | Description |
|---|---|
| `--pdf` | Path to the source PDF |
| `--mxl` | Directory containing the `.mxl` files extracted by Audiveris |
| `--vault` | Output path for the vault JSON (created or updated) |
| `--offset 1` | Grade 3 book starts at printed page 2, so offset = 1 |

**Expected output:**
```
09:12:01 [INFO] Book ID   : trinity_grade3_theory
09:12:01 [INFO] PDF path  : data/visual_assets/trinity_grade3_theory.pdf
09:12:01 [INFO] Total PDF pages: 62 | Pages to process: 62
09:12:02 [INFO] Page  1/62 | quality=sparse | notation=✓
09:12:03 [INFO] Page  2/62 | quality=sparse | notation=✓
...
09:14:10 [INFO] Ingestion complete — success=62 skipped=0 errors=0 | vault: local_vault.json
```

Pages with `notation=✓` have a matching MXL file and will show rendered
notation in the UI. Pages with `notation=✗` will show the PNG image instead.

### 4.3 Validate coverage

```powershell
python -m tools.validate_coverage local_vault.json
```

**Expected output:**
```
============================================================
Book: trinity_grade3_theory
============================================================
  Total pages registered : 62
  Text quality:
    Rich   : 28
    Sparse : 28
    Empty  : 6
  Notation:
    With MXL    : 42
    Without MXL : 20

✅  Vault OK
```

### 4.4 Re-run options

```powershell
# Re-process only specific pages (e.g. after fixing MXL files for pages 5 and 6)
python -m skills.ingestion_pipeline `
    --pdf data/visual_assets/trinity_grade3_theory.pdf `
    --mxl data/grade3_theory_mxl_extracted `
    --pages 5 6

# Force re-process all pages even if already in vault
python -m skills.ingestion_pipeline `
    --pdf data/visual_assets/trinity_grade3_theory.pdf `
    --mxl data/grade3_theory_mxl_extracted `
    --overwrite
```

### 4.5 Adding a new grade book later

```powershell
# Run ingestion again with the new PDF — it appends to the same vault
python -m skills.ingestion_pipeline `
    --pdf  data/visual_assets/trinity_grade4_theory.pdf `
    --mxl  data/grade4_theory_mxl_extracted `
    --vault local_vault.json `
    --offset 1

# Validate both books are now present
python -m tools.validate_coverage local_vault.json
```

Then add a new `"trinity_grade4_theory"` block to
`config/syllabus_content.json` following the same structure as the
Grade 3 block.

---

## 5. Streamlit UI Flow

The Streamlit app is the main student-facing interface. It provides
rendered notation, the chat tutor, and practice questions.

### 5.1 Prerequisites for the UI

- Vault must exist: complete Section 4 first
- Ollama must be running in a separate terminal (for local mode)

```powershell
# Terminal 1 — keep this running
ollama serve
```

### 5.2 Launch the UI

```powershell
# Terminal 2 — activate venv and start Streamlit
venv\Scripts\activate
streamlit run ui/streamlit_app.py
```

Streamlit will print:
```
  You can now view your Streamlit app in your browser.
  Local URL:  http://localhost:8501
```

Open `http://localhost:8501` in your browser. The app opens automatically
on most systems.

### 5.3 Using the UI

**Left panel — Lesson:**
- Use the dropdown at the top to navigate between pages
- The rendered notation appears automatically for pages that have MXL files
- Pages without MXL show the full-page PNG image instead
- The progress bar shows your mastery level for the current topic
- Expand "Page text" to read the teaching content from the book

**Right panel — Chat:**
- Type any question about the current topic in the input box at the bottom
- Click **🎯 Practice question** to get a challenge question
- Answer the challenge question in the same input box
- The tutor gives immediate feedback and tracks your score

**Sidebar (click `>` top-left):**
- Switch between Local (Ollama) and Cloud (Claude) engines
- Reload vault if you re-ran ingestion while the UI was open
- Clear the chat history

### 5.4 Switch to Claude cloud mode

```powershell
# Set your API key (or add to .env)
$env:ANTHROPIC_API_KEY = "sk-ant-..."

streamlit run ui/streamlit_app.py
```

Then select **cloud (Claude)** in the sidebar engine switcher.

---

## 6. Terminal Chat Mode

For quick testing without the browser UI:

```powershell
# Local Ollama, starting at book page 7 (PDF page 6 = compound time)
python app.py --page 6 --engine local

# Cloud Claude
python app.py --page 6 --engine claude

# Available commands while running:
#   challenge   — get a practice question
#   quit        — exit
```

### Smoke test — verify 7 key pages answer correctly

```powershell
python app.py --smoke-test --engine local
```

Expected output:
```
Smoke test — 7 queries
==================================================
  ✅  p.07  What does 6/8 mean?
  ✅  p.19  What is different about melodic minor going up?
  ✅  p.20  How many sharps does D major have?
  ✅  p.29  What is a major 6th?
  ✅  p.33  What Roman numeral labels the dominant triad?
  ✅  p.48  What is a perfect cadence?
  ✅  p.51  What does Vivo mean?
==================================================
  Passed: 7/7
```

---

## 7. VS Code Debug Configurations

Add these entries to `.vscode/launch.json` for one-click debugging:

```jsonc
{
    "version": "0.2.0",
    "configurations": [

        {
            "name": "Run: Ingestion Pipeline",
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/skills/ingestion_pipeline.py",
            "console": "integratedTerminal",
            "cwd": "${workspaceFolder}",
            "python": "${workspaceFolder}/venv/Scripts/python.exe",
            "args": [
                "--pdf",    "data/visual_assets/trinity_grade3_theory.pdf",
                "--mxl",   "data/grade3_theory_mxl_extracted",
                "--vault", "local_vault.json",
                "--offset", "1"
            ]
        },

        {
            "name": "Run: Validate Coverage",
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/tools/validate_coverage.py",
            "console": "integratedTerminal",
            "cwd": "${workspaceFolder}",
            "python": "${workspaceFolder}/venv/Scripts/python.exe",
            "args": ["local_vault.json"]
        },

        {
            "name": "Run: Terminal Tutor (page 6, local)",
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/app.py",
            "console": "integratedTerminal",
            "cwd": "${workspaceFolder}",
            "python": "${workspaceFolder}/venv/Scripts/python.exe",
            "args": ["--page", "6", "--engine", "local"]
        },

        {
            "name": "Run: Smoke Test",
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/app.py",
            "console": "integratedTerminal",
            "cwd": "${workspaceFolder}",
            "python": "${workspaceFolder}/venv/Scripts/python.exe",
            "args": ["--smoke-test", "--engine", "local"]
        }

    ]
}
```

Note: Streamlit cannot be launched via debugpy. Use the integrated terminal:
```powershell
streamlit run ui/streamlit_app.py
```

---

## 8. Full Reset

If something is badly broken and you want to start fresh:

```powershell
# Delete the generated artefacts (NOT the source files)
Remove-Item local_vault.json -ErrorAction SilentlyContinue
Remove-Item data/progress.json -ErrorAction SilentlyContinue

# Re-run ingestion from scratch
python -m skills.ingestion_pipeline `
    --pdf  data/visual_assets/trinity_grade3_theory.pdf `
    --mxl  data/grade3_theory_mxl_extracted `
    --vault local_vault.json `
    --offset 1
```

To also reset the venv:
```powershell
Remove-Item -Recurse -Force venv
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

---

## 9. Files You Should Never Edit Manually

| File | Reason |
|---|---|
| `local_vault.json` | Generated by ingestion — any manual edits are overwritten on next run |
| `data/progress.json` | Written by the progress tracker — editing will corrupt student state |
| `output/pages/*.png` | Generated by Audiveris / PDF renderer — source is the PDF |

---

## 10. Files Safe to Edit

| File | What you can do |
|---|---|
| `config/syllabus_content.json` | Add / improve topic rules, challenge questions, teaching tips |
| `skills/prompt_builder.py` | Tune the LLM system prompt and feedback style |
| `tools/llm_client.py` | Change default models or temperature settings |
| `ui/streamlit_app.py` | Adjust UI layout, colours, panel sizes |
| `.env` | Change engine, model, API keys |