# Architectural Decision Records (ADR)

This document tracks the technical rationales, preemptive guardrails, and scope boundaries established for the Local AI Music Theory Tutor project. These decisions directly address the resource constraints of hosting models and parsing complex schemas locally on a standard developer machine.

---

## ADR 1: Notation Token Abstraction (Upfront Ingestion Compaction)

### Context & Problem
Optical Music Recognition (OMR) outputs, specifically MusicXML, are incredibly verbose and highly nested XML structural trees. A single measure containing basic eighth-note configurations can generate thousands of characters of code markup (e.g., `<step>`, `<octave>`, `<duration>`, `<beam>`). 
Feeding raw MusicXML strings directly into a local instruction-tuned LLM (such as Llama-3-8B or Mistral-7B) causes three critical failures:
1. **The Token Bomb:** Rapidly exhausts the local engine's attention window, causing extreme execution latency.
2. **Context Degradation ("Lost in the Middle"):** Drowns the underlying semantic meaning of the notes in a sea of repetitive tags, causing the model to hallucinate or drop its system prompt directives.
3. **Spatial Failure:** Small LLMs struggle to compute visual or arithmetic distances (like ledger lines) from raw nested arrays.

### Decision
We will execute an **Ingestion-Time Notation Abstractor** as a static, offline process (Phase 1, Step 2). We parse the raw `.musicxml` file immediately using python's `music21` library and flatten it into a compact, human-readable JSON array of measure-sequenced pitches (e.g., `{"measure_1": [{"pitch": "E6", "type": "quarter"}]}`).

### Consequences
* **Pros:** Reduces context token consumption by roughly 85% to 90%. Completely eliminates runtime structural conversion latency. Protects the local model's attention span, resulting in deterministic and accurate note identification.
* **Cons:** Requires a strict schema compilation pass during the ingestion pipeline before data is usable by the application runtime.

---

## ADR 2: Visual-Only Human-in-the-Loop (HITL) Quality Assurance

### Context & Problem
Audiveris, like all OMR software, is highly sensitive to background noise, low-contrast ink variants (such as purple educational ink highlights), and complex graphical symbols like handwritten-style test circles. Manually scanning and verifying raw MusicXML strings line-by-line in a text editor to identify these missing elements or broken notes is functionally impossible and error-prone for a developer.

### Decision
The data validation step will be strictly visual. Verification happens across two decoupled graphical gates:
1. **Upstream GUI Optimization:** Correcting missing ledger lines, artifact anomalies, and color-coded omissions directly inside the Audiveris GUI wrapper *before* selecting the export option.
2. **Side-by-Side Presentation Diff:** Performing final acceptance testing by comparing the visual output of the generated XML inside an OpenSheetMusicDisplay (OSMD) browser sandbox canvas against the original source textbook image. If they look visually identical, the file is committed to the database.

### Consequences
* **Pros:** Leverages high-speed human visual processing to catch layout errors instantly, avoiding tedious text-based debugging of raw code strings.
* **Cons:** Introduces a manual step in the otherwise automated pipeline, making generation a deliberate, structured page-by-page effort.

---

## ADR 3: Strict Decoupling of Presentational vs. Analytical Data

### Context & Problem
The application requires the raw MusicXML string to visually render beautiful vector notation for the student via JavaScript. However, as outlined in ADR 1, the local LLM cannot handle that same raw XML data without experiencing token-bloat failures.

### Decision
We split the data layer inside `local_vault.json` into two separate streams under the same page dictionary object:
1. `raw_musicxml_presentation_string`: Sent exclusively to the frontend **OpenSheetMusicDisplay (OSMD)** web view engine.
2. `llm_notation_abstract`: Sent exclusively to the backend **Ollama** instruction engine.

### Consequences
* **Pros:** Perfect segregation of system concerns. The frontend receives clean rendering data, while the AI model receives clean conversational data.
* **Cons:** Modestly increases the overall storage size of `local_vault.json` since both representations are maintained concurrently.

---

## ADR 4: Page-Bounded Session Context Window

### Context & Problem
Allowing an LLM to look across an entire textbook during an active learning session introduces cross-talk hallucinations. For example, the model may confuse an exercise on Page 2 with an exercise on Page 15, or try to teach Grade 5 rules to a student currently studying a Grade 3 chapter.

### Decision
The default application state will enforce a strict, page-bounded context window based on the user's active screen navigation. When a student transitions between pages, the orchestrator completely replaces the previous page text and JSON abstract arrays inside the context window. However, the data schema wrapper is explicitly structured as an expandable collection array (`current_pages = [page_selection]`) to gracefully support multi-page synthesis in later releases without breaking the core backend engine.

### Consequences
* **Pros:** Drastically simplifies context management, guarantees zero multi-page cross-talk, and maintains a highly focused attention vector for the model.
* **Cons:** Prevents cross-unit comparative questioning by the student unless explicitly accounted for by updating the active page range array.

---

## ADR 5: Audio Processing Deferral from MVP

### Context & Problem
Adding local Speech-to-Text (Whisper) and Text-to-Speech (such as Kokoro or system speech engines) adds significant latency, audio device thread-management complexity, and extra resource competition for the local CPU/GPU layer while the LLM is running inference.

### Decision
We strip the audio layer entirely out of the initial MVP specification. The initial release focuses purely on text-based messaging and chat interface paradigms to validate the accuracy of the notation abstractor, prompt compliance, and layout rendering pipelines first.

### Consequences
* **Pros:** Drastically lowers the surface area for software failures, shortens time-to-market, and frees up local hardware processing cycles entirely for the LLM inference loop.
* **Cons:** Requires the student to use a keyboard or mouse instead of a completely hands-free physical piano interaction interface during the early alpha test phase.