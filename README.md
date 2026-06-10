# Local AI Music Theory Tutor (MVP Blueprint)

An offline, resource-isolated Python tutor harness built to guide young students through music theory page-by-page. It uses an **Ingestion-Time Notation Abstractor** to transform heavy MusicXML payloads into compact, token-efficient JSON tokens, saving local context windows from degradation.

## 1. System Directory Map
```text
music_tutor_project/
│
├── data/
│   ├── raw_inputs/           # Place source PDFs and Audiveris .musicxml exports here
│   │   ├── page_1.pdf
│   │   └── page_1.musicxml
│   └── local_vault.json      # Compiled target production RAG database
│
├── src/
│   ├── ingestion/
│   │   ├── extract_text.py   # Step 1: Extract textual markdown from PDF pages
│   │   ├── abstract_xml.py   # Step 2: Extract notes/rhythms into clean JSON
│   │   └── compile_vault.py  # Step 3: Compile components into local_vault.json
│   │
│   ├── runtime/
│   │   ├── orchestrator.py   # Local Ollama model router & prompt assembly
│   │   └── app.py            # Dual-column Streamlit UI + Javascript OSMD panel
│   │
│   └── utils/
│       └── schemas.py        # Shared Pydantic data schemas
│
└── requirements.txt