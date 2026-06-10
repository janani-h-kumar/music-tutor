"""
tools/llm_client.py
--------------------
Atomic tool: single entry-point for all LLM calls.

Supports two backends selected by the TUTOR_ENGINE environment variable
(or the `engine` argument):

  "local"  — Ollama running locally (default model: qwen2.5:3b)
  "claude" — Anthropic Claude API (default model: claude-sonnet-4-6)

Two call modes
--------------
  generate_response()         — returns full reply as a string (blocking)
  generate_response_stream()  — yields reply tokens as a generator (streaming)

Use generate_response_stream() in the Streamlit UI for perceived speed.
Use generate_response() in the terminal harness and tests.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Generator

# Ollama
try:
    import ollama as _ollama
except ImportError:
    _ollama = None

# Anthropic
try:
    import anthropic as _anthropic
except ImportError:
    _anthropic = None


# ---------------------------------------------------------------------------
# Defaults  (override via env vars or config dict)
# ---------------------------------------------------------------------------

_DEFAULTS = {
    "local": {
        "model":       os.environ.get("OLLAMA_MODEL",  "qwen2.5:3b"),
        "host":        os.environ.get("OLLAMA_HOST",   "http://localhost:11434"),
        "temperature": float(os.environ.get("OLLAMA_TEMP", "0.3")),
    },
    "claude": {
        "model":       os.environ.get("CLAUDE_MODEL",  "claude-sonnet-4-6"),
        "api_key":     os.environ.get("ANTHROPIC_API_KEY", ""),
        "max_tokens":  int(os.environ.get("CLAUDE_MAX_TOKENS", "1024")),
        "temperature": float(os.environ.get("CLAUDE_TEMP", "0.4")),
    },
}


# ---------------------------------------------------------------------------
# Public API — blocking
# ---------------------------------------------------------------------------

def generate_response(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None = None,
    engine:        str | None = None,
    config:        dict | None = None,
) -> str:
    """
    Call the LLM and return the full reply as a string.

    Parameters
    ----------
    system_prompt : system instruction block
    user_message  : student's input text
    image_path    : optional image for vision queries (PNG/JPG)
    engine        : "local" | "claude" | None (falls back to TUTOR_ENGINE env var)
    config        : dict of overrides merged onto _DEFAULTS[engine]

    Returns
    -------
    str — complete model response
    """
    engine = _resolve_engine(engine)
    cfg    = {**_DEFAULTS[engine], **(config or {})}

    if engine == "local":
        return _call_ollama(system_prompt, user_message, image_path, cfg)
    else:
        return _call_claude(system_prompt, user_message, image_path, cfg)


# ---------------------------------------------------------------------------
# Public API — streaming
# ---------------------------------------------------------------------------

def generate_response_stream(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None = None,
    engine:        str | None = None,
    config:        dict | None = None,
) -> Generator[str, None, None]:
    """
    Call the LLM and yield reply tokens one chunk at a time.

    Usage in Streamlit
    ------------------
        with st.chat_message("assistant"):
            placeholder = st.empty()
            full_reply  = ""
            for chunk in generate_response_stream(system, user):
                full_reply += chunk
                placeholder.markdown(full_reply + "▌")
            placeholder.markdown(full_reply)

    Yields
    ------
    str — successive text chunks from the model
    """
    engine = _resolve_engine(engine)
    cfg    = {**_DEFAULTS[engine], **(config or {})}

    if engine == "local":
        yield from _stream_ollama(system_prompt, user_message, image_path, cfg)
    else:
        yield from _stream_claude(system_prompt, user_message, image_path, cfg)


def get_active_engine() -> str:
    """Return the currently configured engine name."""
    return _resolve_engine(None)


# ---------------------------------------------------------------------------
# Backend: Ollama — blocking
# ---------------------------------------------------------------------------

def _call_ollama(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None,
    cfg:           dict,
) -> str:
    if _ollama is None:
        raise ImportError(
            "ollama package required: pip install ollama --break-system-packages"
        )

    messages = _build_ollama_messages(system_prompt, user_message, image_path)
    client   = _ollama.Client(host=cfg["host"])

    response = client.chat(
        model   = cfg["model"],
        messages= messages,
        options = {"temperature": cfg["temperature"]},
    )
    return response["message"]["content"].strip()


# ---------------------------------------------------------------------------
# Backend: Ollama — streaming
# ---------------------------------------------------------------------------

def _stream_ollama(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None,
    cfg:           dict,
) -> Generator[str, None, None]:
    if _ollama is None:
        raise ImportError(
            "ollama package required: pip install ollama --break-system-packages"
        )

    messages = _build_ollama_messages(system_prompt, user_message, image_path)
    client   = _ollama.Client(host=cfg["host"])

    for chunk in client.chat(
        model   = cfg["model"],
        messages= messages,
        options = {"temperature": cfg["temperature"]},
        stream  = True,
    ):
        token = chunk.get("message", {}).get("content", "")
        if token:
            yield token


def _build_ollama_messages(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None,
) -> list[dict]:
    messages = [{"role": "system", "content": system_prompt}]
    if image_path:
        img_b64 = _encode_image(image_path)
        messages.append({
            "role":    "user",
            "content": user_message,
            "images":  [img_b64],
        })
    else:
        messages.append({"role": "user", "content": user_message})
    return messages


# ---------------------------------------------------------------------------
# Backend: Claude — blocking
# ---------------------------------------------------------------------------

def _call_claude(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None,
    cfg:           dict,
) -> str:
    client  = _get_claude_client(cfg)
    content = _build_claude_user_content(user_message, image_path)

    message = client.messages.create(
        model      = cfg["model"],
        max_tokens = cfg["max_tokens"],
        system     = system_prompt,
        messages   = [{"role": "user", "content": content}],
        temperature= cfg["temperature"],
    )
    return message.content[0].text.strip()


# ---------------------------------------------------------------------------
# Backend: Claude — streaming
# ---------------------------------------------------------------------------

def _stream_claude(
    system_prompt: str,
    user_message:  str,
    image_path:    str | Path | None,
    cfg:           dict,
) -> Generator[str, None, None]:
    client  = _get_claude_client(cfg)
    content = _build_claude_user_content(user_message, image_path)

    with client.messages.stream(
        model      = cfg["model"],
        max_tokens = cfg["max_tokens"],
        system     = system_prompt,
        messages   = [{"role": "user", "content": content}],
        temperature= cfg["temperature"],
    ) as stream:
        for token in stream.text_stream:
            yield token


def _get_claude_client(cfg: dict):
    if _anthropic is None:
        raise ImportError(
            "anthropic package required: pip install anthropic --break-system-packages"
        )
    api_key = cfg.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY is not set. "
            "Export it or pass config={'api_key': '...'}."
        )
    return _anthropic.Anthropic(api_key=api_key)


def _build_claude_user_content(
    user_message: str,
    image_path:   str | Path | None,
) -> list | str:
    if image_path:
        img_b64    = _encode_image(image_path)
        media_type = _media_type(image_path)
        return [
            {
                "type": "image",
                "source": {
                    "type":       "base64",
                    "media_type": media_type,
                    "data":       img_b64,
                },
            },
            {"type": "text", "text": user_message},
        ]
    return user_message


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_engine(engine: str | None) -> str:
    if engine and engine in ("local", "claude"):
        return engine
    env = os.environ.get("TUTOR_ENGINE", "local").lower()
    return env if env in ("local", "claude") else "local"


def _encode_image(image_path: str | Path) -> str:
    with open(image_path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def _media_type(image_path: str | Path) -> str:
    suffix = Path(image_path).suffix.lower()
    return {
        ".png":  "image/png",
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif":  "image/gif",
        ".webp": "image/webp",
    }.get(suffix, "image/png")


# ---------------------------------------------------------------------------
# CLI smoke-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    engine = sys.argv[1] if len(sys.argv) > 1 else "local"
    print(f"Testing engine: {engine} (streaming)")

    full = ""
    for chunk in generate_response_stream(
        system_prompt = "You are a helpful music theory tutor.",
        user_message  = "What is a perfect cadence? One sentence please.",
        engine        = engine,
    ):
        print(chunk, end="", flush=True)
        full += chunk
    print(f"\n\nFull reply ({len(full)} chars)")
