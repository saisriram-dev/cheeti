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


def razorpay_key_id() -> str | None:
    """Razorpay key id (test mode for the pilot)."""
    return get_key("RAZORPAY_KEY_ID")


def razorpay_key_secret() -> str | None:
    """Razorpay key secret: signs orders and checks payment signatures. Never logged."""
    return get_key("RAZORPAY_KEY_SECRET")


def razorpay_webhook_secret() -> str | None:
    """Razorpay webhook secret, for checking webhook signatures."""
    return get_key("RAZORPAY_WEBHOOK_SECRET")


def razorpay_enabled() -> bool:
    """Real (test-mode) Razorpay only when both its key id and secret are set."""
    return razorpay_key_id() is not None and razorpay_key_secret() is not None


def wispr_key() -> str | None:
    """Wispr Flow API key."""
    return get_key("WISPR_API_KEY")


# Sarvam text-to-speech voice (F06b). Names and ranges from docs.sarvam.ai (Dec 2026):
# models bulbul:v3 (API default) and bulbul:v4-flash; pace 0.5-2.0; temperature 0.01-1.0.
TTS_MODELS = ("bulbul:v3", "bulbul:v4-flash")
TTS_PACE_RANGE = (0.5, 2.0)
TTS_TEMPERATURE_RANGE = (0.01, 1.0)


def _env_float(name: str, default: float, low: float, high: float) -> float:
    """A number from env, or `default` when missing, broken or out of range."""
    raw = get_key(name)
    try:
        value = float(raw) if raw is not None else default
    except ValueError:
        return default
    return value if low <= value <= high else default


def tts_model() -> str:
    """TTS_MODEL: bulbul:v3 (default) or bulbul:v4-flash."""
    model = get_key("TTS_MODEL")
    return model if model in TTS_MODELS else "bulbul:v3"


def tts_speaker() -> str | None:
    """TTS_SPEAKER, or None for the model's default speaker (checked in tts.py)."""
    speaker = get_key("TTS_SPEAKER")
    return speaker.lower() if speaker else None


def tts_pace() -> float:
    """TTS_PACE, 0.5-2.0, default 1.0."""
    return _env_float("TTS_PACE", 1.0, *TTS_PACE_RANGE)


def tts_temperature() -> float:
    """TTS_TEMPERATURE, 0.01-1.0, default 0.5 (lower = steadier voice)."""
    return _env_float("TTS_TEMPERATURE", 0.5, *TTS_TEMPERATURE_RANGE)


def tts_preprocess() -> bool:
    """TTS_PREPROCESS: let Sarvam normalise numbers and English words (default off)."""
    return (get_key("TTS_PREPROCESS") or "").lower() in ("1", "true", "yes", "on")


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
        "languages": ["te-en", "hi-en", "en", "kn-en"],
        "version": "finale",
    }
