"""Provider-abstracted multilingual speech-to-text transcription service.

Default provider: Groq Whisper (`whisper-large-v3-turbo`) using the existing `GROQ_API_KEY`.
Zero new paid APIs required. Falls back cleanly with structured error messages when no
provider key is configured or outbound network access fails.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any

import httpx

from backend.config import GROQ_API_KEY

GROQ_WHISPER_MODEL = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo").strip()

# Map Whisper ISO-639-1 / full language names to BCP-47 tags used by Twiggy Genie
_WHISPER_LANG_TO_BCP47: dict[str, str] = {
    "en": "en-IN", "english": "en-IN",
    "ta": "ta-IN", "tamil": "ta-IN",
    "ml": "ml-IN", "malayalam": "ml-IN",
    "hi": "hi-IN", "hindi": "hi-IN",
    "kn": "kn-IN", "kannada": "kn-IN",
    "te": "te-IN", "telugu": "te-IN",
    "mr": "mr-IN", "marathi": "mr-IN",
    "bn": "bn-IN", "bengali": "bn-IN",
    "gu": "gu-IN", "gujarati": "gu-IN",
    "pa": "pa-IN", "punjabi": "pa-IN",
    "ur": "ur-IN", "urdu": "ur-IN",
    "fr": "fr-FR", "french": "fr-FR",
    "it": "it-IT", "italian": "it-IT",
    "es": "es-ES", "spanish": "es-ES",
    "de": "de-DE", "german": "de-DE",
    "pt": "pt-PT", "portuguese": "pt-PT",
    "ar": "ar-SA", "arabic": "ar-SA",
    "ja": "ja-JP", "japanese": "ja-JP",
    "zh": "zh-CN", "chinese": "zh-CN",
    "ko": "ko-KR", "korean": "ko-KR",
}

# Whisper expects short ISO-639-1 hints (do NOT pass romanized codes like ta-Latn)
_HINT_TO_ISO = {
    "en-IN": "en", "en": "en",
    "ta-IN": "ta", "ta": "ta",
    "ml-IN": "ml", "ml": "ml",
    "hi-IN": "hi", "hi": "hi",
    "kn-IN": "kn", "kn": "kn",
    "te-IN": "te", "te": "te",
    "mr-IN": "mr", "mr": "mr",
    "bn-IN": "bn", "bn": "bn",
    "fr-FR": "fr", "fr": "fr",
    "it-IT": "it", "it": "it",
    "es-ES": "es", "es": "es",
    "de-DE": "de", "de": "de",
}

SUPPORTED_STT_LANGUAGES = sorted({
    "en", "ta", "ml", "hi", "kn", "te", "mr", "bn", "gu", "pa", "ur",
    "fr", "it", "es", "de", "pt", "ar", "ja", "zh", "ko",
})


class TranscriptionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        ...

    @abstractmethod
    def transcribe(
        self,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: str | None = None,
    ) -> dict[str, Any]:
        ...


class GroqWhisperProvider(TranscriptionProvider):
    name = "groq_whisper"

    def __init__(self, api_key: str = GROQ_API_KEY, model: str = GROQ_WHISPER_MODEL):
        self.api_key = (api_key or "").strip()
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def transcribe(
        self,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: str | None = None,
    ) -> dict[str, Any]:
        if not self.is_configured():
            return {
                "ok": False,
                "provider": self.name,
                "error": "GROQ_API_KEY is not configured on the backend for Whisper transcription.",
                "code": "not_configured",
            }
        if not audio_bytes or len(audio_bytes) < 500:
            return {
                "ok": False,
                "provider": self.name,
                "error": "Audio recording is too short or empty. Please speak clearly and try again.",
                "code": "empty_audio",
            }

        data: dict[str, str] = {
            "model": self.model,
            "response_format": "verbose_json",
            "temperature": "0",
            # Gentle food-ordering vocabulary prompt helps accuracy on Indian dishes & code-switching
            "prompt": "Food ordering request: biryani, masala dosa, paneer butter masala, idli, vada, gulab jamun, pani puri, pav bhaji, spicy, veg, jain, rupees.",
        }
        iso_hint = _HINT_TO_ISO.get((language_hint or "").strip())
        if iso_hint:
            data["language"] = iso_hint

        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (filename or "recording.webm", audio_bytes, content_type or "audio/webm")},
                data=data,
                timeout=30.0,
            )
            if resp.status_code != 200:
                detail = resp.text[:250]
                try:
                    detail = resp.json().get("error", {}).get("message", detail)
                except Exception:
                    pass
                return {
                    "ok": False,
                    "provider": self.name,
                    "error": f"Transcription API error ({resp.status_code}): {detail}",
                    "code": f"http_{resp.status_code}",
                }
            payload = resp.json()
            text = (payload.get("text") or "").strip()
            raw_lang = (payload.get("language") or "").strip().lower()
            detected_bcp47 = _WHISPER_LANG_TO_BCP47.get(raw_lang, raw_lang or "en-IN")
            return {
                "ok": bool(text),
                "text": text,
                "detected_language": detected_bcp47,
                "raw_language": raw_lang or None,
                "duration_seconds": payload.get("duration"),
                "provider": self.name,
                "model": self.model,
                "error": None if text else "No speech detected in the recording.",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": self.name,
                "error": f"Could not reach transcription service: {exc}",
                "code": "network_error",
            }


def get_transcription_provider() -> TranscriptionProvider:
    """Return the active STT provider (easy to swap without modifying routes or the agent)."""
    return GroqWhisperProvider()


def get_transcription_capabilities() -> dict[str, Any]:
    provider = get_transcription_provider()
    return {
        "provider": provider.name,
        "configured": provider.is_configured(),
        "model": GROQ_WHISPER_MODEL,
        "auto_detect": True,
        "supported_languages_sample": SUPPORTED_STT_LANGUAGES,
        "note": (
            "Groq Whisper auto-detects spoken language across 90+ languages (including English, "
            "Tamil, Malayalam, Hindi, Kannada, Telugu, French, and Italian). "
            "Code-switched speech (Tanglish/Manglish/Hinglish) may be transcribed in mixed script."
        ),
    }


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    content_type: str = "audio/webm",
    language_hint: str | None = None,
) -> dict[str, Any]:
    provider = get_transcription_provider()
    return provider.transcribe(
        audio_bytes=audio_bytes,
        filename=filename,
        content_type=content_type,
        language_hint=language_hint,
    )
