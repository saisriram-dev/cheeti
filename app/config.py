"""Read API keys from environment variables and decide demo mode.

Env values are read on every call, so tests can change them with monkeypatch.
A key counts as missing when it is empty or still a placeholder ("your_...").
"""

import os


def get_key(name: str) -> str | None:
    """Return the stripped env value, or None if it is missing or a placeholder."""
    value = (os.environ.get(name) or "").strip()
    if not value or value.lower().startswith("your_"):
        return None
    return value


def sarvam_key() -> str | None:
    """Sarvam key for speech-to-text and text-to-speech."""
    return get_key("SARVAM_API_KEY")


def gemini_key() -> str | None:
    """Gemini key (optional milestone only)."""
    return get_key("GEMINI_API_KEY")


def gemini_model() -> str | None:
    """Gemini model name (optional milestone only)."""
    return get_key("GEMINI_MODEL")


def demo_mode() -> bool:
    """Demo mode = no Sarvam key: browser voice + saved samples."""
    return sarvam_key() is None


def llm_enabled() -> bool:
    """Gemini is on only when both its key and model are set."""
    return gemini_key() is not None and gemini_model() is not None


def health() -> dict:
    """Payload for GET /api/health."""
    voice = "browser" if demo_mode() else "sarvam"
    return {
        "ok": True,
        "demo_mode": demo_mode(),
        "stt": voice,
        "tts": voice,
        "llm": "gemini" if llm_enabled() else "off",
    }
