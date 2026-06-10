========================================================================================
PHASE 1: OFFLINE DATA INGESTION PIPELINE (Executed Once Per Page Asset)
========================================================================================

  [ Page PDF File ] ───────► (extract_text.py) ───────► Markdown Content ──┐
                                                                           │
  [ Audiveris OMR ]                                                        ▼
  .musicxml export ────────► (abstract_xml.py) ───────► Compact JSON ───┼─► [ compile_vault.py ] ──► [ data/local_vault.json ]
  (Visual Verification)       Using music21             Notation Summary   │
                                                                           │
  Raw .musicxml Source Payload String ─────────────────────────────────────┘

========================================================================================
PHASE 2: DESKTOP APPLICATION RUNTIME (Local Execution Loop)
========================================================================================

  ┌────────────────────────────────────────────────────────────────────────────────────┐
  │ STREAMLIT INTERACTIVE GRAPHICAL CONSOLE                                            │
  │                                                                                    │
  │  ┌──────────────────────────────┐     ┌─────────────────────────────────────────┐  │
  │  │ LEFT PANEL: CURRICULUM VIEW  │     │ RIGHT PANEL: DISCUSSION CONSOLE         │  │
  │  │                              │     │                                         │  │
  │  │  [Page Selector Dropdown]    │     │  Tutor: "Let's read the Haydn excerpt!"  │  │
  │  │  - Markdown Text Instructions│     │  Child: "What clef is this piece in?"   │  │
  │  │  - OSMD Webview Renderer     │     │                                         │  │
  │  │    (Draws Vector Notes)      │     └────────────────────┬────────────────────┘  │
  │  └──────────────┬───────────────┘                          │                       │
  └─────────────────┼──────────────────────────────────────────┼───────────────────────┘
                    │                                          │
                    │ Requests Raw XML String                  │ Requests Text + Compact JSON Context
                    ▼                                          ▼
  ┌────────────────────────────────────────────────────────────────────────────────────┐
  │ SYSTEM DATABASE REPOSITORY                                                         │
  │                                                                                    │
  │                       [ data/local_vault.json ] Target Data Core                   │
  └────────────────────────────────────────────────────────────┬───────────────────────┘
                                                               │
                                                               ▼
                                                [ Local Ollama Inference Host ]
                                                 (Llama-3-8B-Instruct / Mistral-7B)