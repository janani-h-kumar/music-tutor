DSL_VERSION: 1.0

1. Purpose

MT-DSL is a loss-minimized, token-efficient representation of MusicXML designed for:

Music RAG systems
Music theory tutoring (Trinity Grades)
Embedding-friendly chunking
LLM reasoning over musical structure

It preserves:

Pitch
Rhythm
Accidentals
Slurs / legato
Bar structure
Basic metadata

It does NOT do inference in Phase 1 (no chord/scale/cadence detection).

2. Core Design Principles
2.1 Hierarchy

META → BAR → NOTE

Lower level overrides higher level.

2.2 Sparse Encoding Rule

Only include fields that exist in MusicXML.

GOOD:
NOTE: PITCH=F#4 DURATION=quarter

BAD:
NOTE: PITCH=F#4 DURATION=quarter DYNAMIC=None ARTICULATION=None

2.3 Token-first format

Prefer:

NOTES: G4 A4 B4
RH: q q q

instead of verbose nested structures.

2.4 RAG Optimization Goal

Each BAR is the primary retrieval unit.

3. META (Score Level)

META:
TITLE=
COMPOSER=
KEY=
MODE=
TIME=
TEMPO=
SCALE=
TOTAL_BARS=

Example:

META:
TITLE=Minuet
COMPOSER=Bach
KEY=G_MAJOR
MODE=major
TIME=4/4
TEMPO=120
SCALE=G_MAJOR

4. BAR LEVEL

BAR <n>:
KEY=
BARLINE=
MOTION=
PATTERN=

Example:

BAR 1:
KEY=G_MAJOR
BARLINE=NORMAL
MOTION=ASCENDING_STEPWISE
PATTERN=SCALE_FRAGMENT

5. NOTE LEVEL
Required fields

NOTE:
PITCH=
DURATION=

Optional fields (only if present)

MIDI=
BEAT=
OFFSET=
VOICE=
STAFF=
ACCIDENTAL=
TIE=
SLUR=
LEGATO=
ARTICULATION=
DYNAMIC=
ORNAMENT=

Example minimal

NOTE:
PITCH=A4
DURATION=quarter

Example full

NOTE:
PITCH=F4
DURATION=eighth
ACCIDENTAL=natural
SLUR=start
ARTICULATION=staccato
BEAT=2

6. RESTS

REST:
DURATION=
BEAT=

Example:

REST:
DURATION=quarter

7. CHORDS

CHORD:
NOTES=
DURATION=
BEAT=

Example:

CHORD:
NOTES=C4 E4 G4
DURATION=half

8. RHYTHM TOKENS

q = quarter
e = eighth
h = half
w = whole
s = sixteenth

Example:
RH: q q e e h

9. ACCIDENTALS RULE

Key signature implies accidentals.

Example:

KEY=G_MAJOR
NOTE: PITCH=F4 (implicitly F#)

Override:

NOTE:
PITCH=F4
ACCIDENTAL=natural

10. SLURS / LEGATO

SLUR=start
SLUR=continue
SLUR=end
LEGATO=true

Example:

NOTE:
PITCH=G4
SLUR=start

NOTE:
PITCH=A4
SLUR=continue

NOTE:
PITCH=B4
SLUR=end

11. ARTICULATION

staccato
tenuto
accent
marcato

Example:

NOTE:
PITCH=C5
ARTICULATION=staccato

12. MOTION (RAG feature)

ASCENDING_STEPWISE
DESCENDING_STEPWISE
LEAP
SEQUENCE
REPETITION

13. SCALE CONTEXT

SCALE=
DEGREE=

Example:

SCALE=G_MAJOR
DEGREE=1 2 3 4

14. HARMONY (future optional)

HARMONY=
ROMAN_NUMERAL=
FUNCTION=

15. PHRASE LEVEL (optional)

PHRASE:
START_BAR=
END_BAR=
TYPE=

Example:

PHRASE:
START_BAR=1
END_BAR=4
TYPE=ASCENDING_SEQUENCE

16. FULL BAR EXAMPLE

BAR 1:
KEY=G_MAJOR
BARLINE=NORMAL
MOTION=ASCENDING_STEPWISE
PATTERN=SCALE_FRAGMENT

NOTE:
PITCH=G4
DURATION=quarter

NOTE:
PITCH=A4
DURATION=quarter

NOTE:
PITCH=B4
DURATION=quarter

NOTE:
PITCH=C5
DURATION=quarter

17. RAG CHUNKING RULE

Each BAR = one retrieval chunk.

Optional chunks:

META
PHRASE
THEORY (future phase)
18. DESIGN SUMMARY

MT-DSL is:

Compact
Human readable
LLM friendly
Token efficient
Suitable for music tutoring RAG