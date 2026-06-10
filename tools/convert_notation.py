"""
tools/convert_notation.py
--------------------------
Atomic tool: converts a MusicXML / MXL file into one of three output formats.

This file REPLACES and consolidates:
  - src/ingestion/abstract_xml.py
  - src/ingestion/music_rag_creator.py
  - src/ingestion/music_xml2dsl_converter.py

All three used music21 for parsing but produced different output formats.
Here they are unified behind a single parse + format-switch.

Output formats
--------------
  "json"  — compact dict (key, time, clef, measures) for LLM context injection
  "dsl"   — human-readable MT-DSL text lines for RAG chunking
  "xml"   — the full expanded MusicXML string (for OSMD rendering)

book_id tagging
---------------
Every output carries the source book_id so RAG entries stay traceable
to the originating PDF when multiple grade books are loaded.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Literal

try:
    import music21 as m21
    from music21 import converter, stream, note, chord, key, meter, clef
except ImportError:
    m21 = None


OutputFormat = Literal["json", "dsl", "xml"]


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def convert_notation(
    mxl_path: str | Path,
    output_format: OutputFormat = "dsl",
    book_id: str = "unknown",
    pdf_page_num: int = 0,
) -> dict | str:
    """
    Parse an MXL/MusicXML file and return the requested representation.

    Parameters
    ----------
    mxl_path      : path to the .mxl or .musicxml file
    output_format : "json", "dsl", or "xml"
    book_id       : source book identifier (e.g. "trinity_grade3")
    pdf_page_num  : originating PDF page number for traceability

    Returns
    -------
    dict  — when output_format == "json"
    str   — when output_format == "dsl" or "xml"
    """
    if m21 is None:
        raise ImportError(
            "music21 is required: pip install music21 --break-system-packages"
        )

    mxl_path = Path(mxl_path)
    if not mxl_path.exists():
        raise FileNotFoundError(f"MXL file not found: {mxl_path}")

    score = _parse_score(mxl_path)

    if output_format == "json":
        return _to_json(score, book_id, pdf_page_num, str(mxl_path))
    elif output_format == "dsl":
        return _to_dsl(score, book_id, pdf_page_num)
    elif output_format == "xml":
        return _to_xml(score)
    else:
        raise ValueError(f"Unknown output_format: {output_format!r}. "
                         f"Choose from 'json', 'dsl', 'xml'.")


# ---------------------------------------------------------------------------
# Parser  (one parse shared across all formats)
# ---------------------------------------------------------------------------

def _parse_score(mxl_path: Path) -> m21.stream.Score:
    """Load MXL into a music21 Score object."""
    try:
        score = converter.parse(str(mxl_path))
    except Exception as exc:
        raise RuntimeError(f"music21 failed to parse {mxl_path}: {exc}") from exc
    return score


# ---------------------------------------------------------------------------
# Format: JSON  (compact dict for LLM context)
# ---------------------------------------------------------------------------

def _to_json(
    score: m21.stream.Score,
    book_id: str,
    pdf_page_num: int,
    source_path: str,
) -> dict:
    """
    Produce a compact JSON-serialisable dict describing the score.

    Structure
    ---------
    {
      "source_book_id": "trinity_grade3",
      "pdf_page_num":   1,
      "source_path":    "...",
      "parts": [
        {
          "part_id": "P1",
          "clef":    "treble",
          "key":     {"tonic": "G", "mode": "major", "sharps": 1},
          "time":    {"numerator": 4, "denominator": 4, "compound": false},
          "measures": [
            {
              "number": 1,
              "notes": [
                {"pitch": "E4", "duration": "quarter",
                 "accidental": null, "is_rest": false},
                ...
              ]
            }
          ]
        }
      ]
    }
    """
    parts_data = []

    for part in score.parts:
        clef_name  = _get_clef(part)
        key_info   = _get_key(part)
        time_info  = _get_time(part)
        measures   = _get_measures(part)

        parts_data.append({
            "part_id":  part.id or "P1",
            "clef":     clef_name,
            "key":      key_info,
            "time":     time_info,
            "measures": measures,
        })

    return {
        "source_book_id": book_id,
        "pdf_page_num":   pdf_page_num,
        "source_path":    source_path,
        "parts":          parts_data,
    }


# ---------------------------------------------------------------------------
# Format: DSL  (human-readable text for RAG chunks)
# ---------------------------------------------------------------------------

def _to_dsl(
    score: m21.stream.Score,
    book_id: str,
    pdf_page_num: int,
) -> str:
    """
    Produce MT-DSL text.  Example output:

        SOURCE: trinity_grade3 | PAGE: 1
        PART: Treble | CLEF: treble | KEY: G major (1 sharp) | TIME: 4/4 (simple)

        BAR 1:
          NOTE E4 quarter
          NOTE D4 quarter
          REST quarter
          NOTE C4 half

        BAR 2:
          ...
    """
    lines: list[str] = [
        f"SOURCE: {book_id} | PAGE: {pdf_page_num}",
    ]

    for part in score.parts:
        clef_name = _get_clef(part)
        key_info  = _get_key(part)
        time_info = _get_time(part)

        key_label  = _format_key_label(key_info)
        time_label = _format_time_label(time_info)

        lines.append(
            f"PART: {part.partName or 'Part'} | "
            f"CLEF: {clef_name} | KEY: {key_label} | TIME: {time_label}"
        )

        for m in part.getElementsByClass("Measure"):
            lines.append(f"\nBAR {m.number}:")
            for el in m.notesAndRests:
                if isinstance(el, note.Rest):
                    lines.append(f"  REST {el.duration.type}")
                elif isinstance(el, note.Note):
                    acc = ""
                    if el.pitch.accidental:
                        acc = f" [{el.pitch.accidental.name}]"
                    lines.append(
                        f"  NOTE {el.nameWithOctave}{acc} {el.duration.type}"
                    )
                elif isinstance(el, chord.Chord):
                    pitches = " ".join(p.nameWithOctave for p in el.pitches)
                    lines.append(
                        f"  CHORD [{pitches}] {el.duration.type}"
                    )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Format: XML  (raw MusicXML string for OSMD)
# ---------------------------------------------------------------------------

def _to_xml(score: m21.stream.Score) -> str:
    """
    Export the score as a MusicXML string (uncompressed).
    OSMD can consume this directly.
    """
    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        score.write("musicxml", fp=tmp_path)
        with open(tmp_path, "r", encoding="utf-8") as fh:
            xml_str = fh.read()
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

    return xml_str


# ---------------------------------------------------------------------------
# Internal helpers — extraction
# ---------------------------------------------------------------------------

def _get_clef(part: m21.stream.Part) -> str:
    for el in part.recurse().getElementsByClass("Clef"):
        return el.name  # e.g. "treble", "bass", "alto"
    return "treble"


def _get_key(part: m21.stream.Part) -> dict:
    for el in part.recurse().getElementsByClass("KeySignature"):
        if isinstance(el, m21.key.Key):
            return {
                "tonic":  el.tonic.name,
                "mode":   el.mode,
                "sharps": el.sharps,   # negative = flats
            }
        else:
            # Plain KeySignature (no tonic info)
            sharps = el.sharps
            return {
                "tonic":  None,
                "mode":   None,
                "sharps": sharps,
            }
    return {"tonic": "C", "mode": "major", "sharps": 0}


def _get_time(part: m21.stream.Part) -> dict:
    for el in part.recurse().getElementsByClass("TimeSignature"):
        num = el.numerator
        den = el.denominator
        # Compound: numerator divisible by 3 and denominator == 8
        compound = (den == 8 and num % 3 == 0 and num > 3)
        return {
            "numerator":   num,
            "denominator": den,
            "compound":    compound,
        }
    return {"numerator": 4, "denominator": 4, "compound": False}


def _get_measures(part: m21.stream.Part) -> list[dict]:
    measures = []
    for m in part.getElementsByClass("Measure"):
        notes_list = []
        for el in m.notesAndRests:
            if isinstance(el, note.Rest):
                notes_list.append({
                    "is_rest":    True,
                    "duration":   el.duration.type,
                    "pitch":      None,
                    "accidental": None,
                })
            elif isinstance(el, note.Note):
                acc = el.pitch.accidental.name if el.pitch.accidental else None
                notes_list.append({
                    "is_rest":    False,
                    "pitch":      el.nameWithOctave,
                    "duration":   el.duration.type,
                    "accidental": acc,
                })
            elif isinstance(el, chord.Chord):
                pitches = [p.nameWithOctave for p in el.pitches]
                notes_list.append({
                    "is_rest":    False,
                    "pitch":      pitches,
                    "duration":   el.duration.type,
                    "accidental": None,
                    "is_chord":   True,
                })
        measures.append({"number": m.number, "notes": notes_list})
    return measures


# ---------------------------------------------------------------------------
# Internal helpers — formatting
# ---------------------------------------------------------------------------

def _format_key_label(key_info: dict) -> str:
    tonic  = key_info.get("tonic")
    mode   = key_info.get("mode")
    sharps = key_info.get("sharps", 0)

    if tonic and mode:
        if sharps > 0:
            acc_str = f"{sharps} sharp{'s' if sharps > 1 else ''}"
        elif sharps < 0:
            flats = abs(sharps)
            acc_str = f"{flats} flat{'s' if flats > 1 else ''}"
        else:
            acc_str = "no sharps or flats"
        return f"{tonic} {mode} ({acc_str})"
    elif sharps == 0:
        return "C major (no sharps or flats)"
    elif sharps > 0:
        return f"{sharps} sharp{'s' if sharps > 1 else ''}"
    else:
        return f"{abs(sharps)} flat{'s' if abs(sharps) > 1 else ''}"


def _format_time_label(time_info: dict) -> str:
    num  = time_info["numerator"]
    den  = time_info["denominator"]
    kind = "compound" if time_info["compound"] else "simple"
    return f"{num}/{den} ({kind})"


# ---------------------------------------------------------------------------
# CLI convenience
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python convert_notation.py <mxl_path> <json|dsl|xml> [book_id] [page_num]")
        sys.exit(1)

    path      = sys.argv[1]
    fmt       = sys.argv[2]
    b_id      = sys.argv[3] if len(sys.argv) > 3 else "unknown"
    page_n    = int(sys.argv[4]) if len(sys.argv) > 4 else 0

    result = convert_notation(path, fmt, b_id, page_n)

    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(result)
