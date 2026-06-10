"""
tools/render_osmd.py
--------------------
Atomic tool: converts a MusicXML string (or MXL file path) into a
self-contained HTML string that renders notation via OpenSheetMusicDisplay.

The HTML is injected into Streamlit via st.components.v1.html().

OSMD version pinned to 1.8.5 (CDN) — tested and stable with the
MusicXML files extracted from the Trinity Grade 3 workbook.

Usage
-----
    from tools.render_osmd import render_osmd_html
    from tools.convert_notation import convert_notation

    xml_str  = convert_notation("page_1.mxl", output_format="xml")
    html_str = render_osmd_html(xml_str, title="Page 1 — New Notes")
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

try:
    from tools.convert_notation import convert_notation
except ImportError:
    convert_notation = None  # graceful degradation; caller can pass xml_str directly


# CDN URL pinned to a stable OSMD release
_OSMD_CDN = (
    "https://cdn.jsdelivr.net/npm/opensheetmusicdisplay@1.8.5/build/"
    "opensheetmusicdisplay.min.js"
)

# Height of the rendered notation panel in pixels
_DEFAULT_HEIGHT = 320


def render_osmd_html(
    xml_source: str,                   # raw MusicXML string
    title: str = "",
    height_px: int = _DEFAULT_HEIGHT,
    zoom: float = 0.9,
) -> str:
    """
    Build an OSMD HTML page from a raw MusicXML string.

    Parameters
    ----------
    xml_source : uncompressed MusicXML text (output of convert_notation(..., "xml"))
    title      : optional label shown above the notation (e.g. "Page 1")
    height_px  : rendered panel height in pixels
    zoom       : OSMD zoom factor (0.5–2.0)

    Returns
    -------
    str — a complete HTML document ready for st.components.v1.html()
    """
    # Encode as base64 so we can safely embed inside the HTML/JS
    xml_b64 = base64.b64encode(xml_source.encode("utf-8")).decode("ascii")

    title_block = f'<p style="font-family:sans-serif;font-size:13px;color:#555;margin:4px 0 8px">{title}</p>' if title else ""

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <script src="{_OSMD_CDN}"></script>
  <style>
    body  {{ margin:0; padding:8px; background:#fafafa; }}
    #osmd {{ width:100%; min-height:{height_px}px; }}
  </style>
</head>
<body>
  {title_block}
  <div id="osmd"></div>
  <script>
    (function() {{
      var b64 = "{xml_b64}";
      var xml = atob(b64);

      var osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay("osmd", {{
        autoResize:          true,
        backend:             "svg",
        drawTitle:           false,
        drawComposer:        false,
        drawCredits:         false,
        drawingParameters:   "default",
        followCursor:        false,
        zoom:                {zoom},
      }});

      osmd.load(xml)
        .then(function() {{ osmd.render(); }})
        .catch(function(err) {{
          document.getElementById("osmd").innerHTML =
            '<p style="color:red;font-family:sans-serif">⚠ Could not render notation: ' +
            err.message + '</p>';
        }});
    }})();
  </script>
</body>
</html>"""

    return html


def render_osmd_from_file(
    mxl_path: str | Path,
    book_id: str = "unknown",
    pdf_page_num: int = 0,
    title: str = "",
    height_px: int = _DEFAULT_HEIGHT,
    zoom: float = 0.9,
) -> str:
    """
    Convenience wrapper: parse an MXL file and return the OSMD HTML.

    Parameters
    ----------
    mxl_path     : path to the .mxl or .musicxml file
    book_id      : for traceability (not rendered, used in convert_notation)
    pdf_page_num : for traceability
    title        : label shown above notation
    height_px    : panel height
    zoom         : OSMD zoom

    Returns
    -------
    str — complete HTML document
    """
    if convert_notation is None:
        raise ImportError(
            "tools.convert_notation is required for render_osmd_from_file(). "
            "Pass xml_source directly to render_osmd_html() instead."
        )

    mxl_path = Path(mxl_path)
    if not mxl_path.exists():
        return _error_html(f"MXL file not found: {mxl_path}")

    try:
        xml_str = convert_notation(
            mxl_path,
            output_format="xml",
            book_id=book_id,
            pdf_page_num=pdf_page_num,
        )
    except Exception as exc:
        return _error_html(f"Notation conversion failed: {exc}")

    return render_osmd_html(xml_str, title=title, height_px=height_px, zoom=zoom)


def _error_html(message: str) -> str:
    return (
        f'<div style="font-family:sans-serif;color:#b00;padding:8px">'
        f'⚠ {message}</div>'
    )


# ---------------------------------------------------------------------------
# CLI convenience — writes an HTML file for browser inspection
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python render_osmd.py <mxl_path> [output.html]")
        sys.exit(1)

    mxl   = sys.argv[1]
    out   = sys.argv[2] if len(sys.argv) > 2 else "osmd_preview.html"
    title = Path(mxl).stem

    html  = render_osmd_from_file(mxl, title=title)
    Path(out).write_text(html, encoding="utf-8")
    print(f"Written to {out}")
