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


def cheeti_secret() -> str | None:
    """Secret for encrypting phone numbers (optional: crypto.py makes one if missing)."""
    return get_key("CHEETI_SECRET")


def public_base_url() -> str | None:
    """Public https address of the app, for links in shared texts."""
    return get_key("PUBLIC_BASE_URL")


def whatsapp_token() -> str | None:
    """WhatsApp Cloud API access token."""
    return get_key("WHATSAPP_TOKEN")


def whatsapp_phone_number_id() -> str | None:
    """WhatsApp Cloud API phone number id."""
    return get_key("WHATSAPP_PHONE_NUMBER_ID")


def whatsapp_verify_token() -> str | None:
    """Token Meta echoes back when verifying the webhook."""
    return get_key("WHATSAPP_VERIFY_TOKEN")


def whatsapp_app_secret() -> str | None:
    """Meta app secret for checking webhook signatures."""
    return get_key("WHATSAPP_APP_SECRET")


def wispr_key() -> str | None:
    """Wispr Flow API key."""
    return get_key("WISPR_API_KEY")


def whatsapp_enabled() -> bool:
    """The WhatsApp bot is on only when token, phone number id and verify token are set."""
    return all((whatsapp_token(), whatsapp_phone_number_id(), whatsapp_verify_token()))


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
        "whatsapp": "on" if whatsapp_enabled() else "off",
        "accounts": True,
        "languages": ["te-en", "en"],
        "version": "finale",
    }
