"""Voicefinder as a Hermes ``text_to_speech`` provider (Voyager 1 over HTTP)."""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Iterator

from . import client, settings
from ._compat import TTSProvider
from .wav import WavPcmParser

log = logging.getLogger("voicefinder")

SETUP_URL = "https://voicefinder.io/en/developers"
SETUP_MESSAGE = (f"Voicefinder is not set up: add VOICEFINDER_API_KEY with `hermes plugins config voicefinder` "
                 f"or Desktop ▸ Settings ▸ Plugins ▸ Voicefinder. Create a key at {SETUP_URL}")
STREAM_SAMPLE_RATE = 24000
VOICE_CACHE_SECONDS = 600
# What Hermes may ask for → what the API can deliver. Every Voicefinder file carries C2PA Content
# Credentials, so the API serves MP3 and WAV only (Opus and raw PCM cannot hold them).
_FORMATS = {
    "mp3": ("mp3_44100_128", ".mp3"),
    "wav": ("wav_44100", ".wav"),
    "flac": ("wav_44100", ".wav"),
    "ogg": ("mp3_44100_128", ".mp3"),
    "opus": ("mp3_44100_128", ".mp3"),
}
_SUFFIX_FORMATS = {".mp3": "mp3", ".wav": "wav", ".flac": "flac", ".ogg": "ogg", ".opus": "opus"}


class VoicefinderTTSProvider(TTSProvider):
    name = "voicefinder"
    display_name = "Voicefinder"
    # Voice bubbles need Opus, which the API does not serve; replies go out as audio attachments.
    voice_compatible = False
    stream_sample_rate = STREAM_SAMPLE_RATE

    def __init__(self) -> None:
        self._voices: list[dict[str, Any]] = []
        self._voices_at = 0.0
        self._voices_lock = threading.Lock()

    # Hermes reads this (with is_available) each time a reply picks its streamer.
    @property
    def streams_pcm(self) -> bool:
        try:
            return settings.streaming_enabled()
        except Exception:
            return False

    def is_available(self) -> bool:
        try:
            return bool(settings.api_key())
        except Exception:
            return False

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": "Voicefinder",
            "badge": "paid",
            "tag": "800+ expressive voices in 68 languages, emotion tags and read direction",
            "env_vars": [{"key": settings.API_KEY_ENV, "prompt": "Voicefinder API key", "url": SETUP_URL}],
        }

    def list_models(self) -> list[dict[str, Any]]:
        return [{"id": settings.DEFAULT_MODEL, "display": "Voyager 1", "max_text_length": 10000}]

    def default_model(self) -> str:
        return settings.DEFAULT_MODEL

    def default_voice(self) -> str:
        return settings.DEFAULT_VOICE

    def list_voices(self) -> list[dict[str, Any]]:
        """The catalogue for the voice picker (free to list), cached for ten minutes."""
        key = settings.api_key()
        if not key:
            return []
        with self._voices_lock:
            if self._voices and time.monotonic() - self._voices_at < VOICE_CACHE_SECONDS:
                return list(self._voices)
            try:
                raw = client.list_voices(api_key=key, base_url=settings.base_url())
            except Exception as exc:
                log.warning("Could not list Voicefinder voices: %s", exc)
                return list(self._voices)
            self._voices = [entry for entry in (_voice_entry(v) for v in raw) if entry]
            self._voices_at = time.monotonic()
            return list(self._voices)

    def warm(self) -> None:
        pass

    def release(self) -> None:
        pass

    def synthesize(self, text: str, output_path: str, *, voice: str | None = None, model: str | None = None,
                   speed: float | None = None, format: str = "mp3", **extra: Any) -> str:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Nothing to say: the text is empty.")
        key = settings.api_key()
        if not key:
            raise ValueError(SETUP_MESSAGE)
        options = settings.resolve(voice, speed)
        api_format, path = _output(format, output_path)
        audio = client.synthesize(api_key=key, base_url=options["base_url"], voice_id=options["voice"],
                                  output_format=api_format, body=client.build_body(text, options))
        _write(path, audio)
        return str(path)

    def stream(self, text: str, *, voice: str | None = None, model: str | None = None,
               format: str = "opus", speed: float | None = None, **extra: Any) -> Iterator[bytes]:
        """int16 mono PCM at 24 kHz for Hermes's streaming voice path, sentence by sentence.

        The API sends the first byte once the whole sentence is rendered and marked. Each call is a
        separate request, so concurrent calls for consecutive sentences are safe.
        """
        if format != "pcm":
            raise NotImplementedError("Voicefinder streams PCM only; Hermes falls back to synthesize().")
        if not isinstance(text, str) or not text.strip():
            return
        key = settings.api_key()
        if not key:
            raise ValueError(SETUP_MESSAGE)
        options = settings.resolve(voice, speed)
        parser = WavPcmParser()
        with client.open_speech(api_key=key, base_url=options["base_url"], voice_id=options["voice"],
                                output_format=f"wav_{STREAM_SAMPLE_RATE}",
                                body=client.build_body(text, options)) as response:
            for chunk in response.iter_bytes():
                pcm = parser.feed(chunk)
                fmt = parser.format
                if fmt is not None and (fmt.sample_rate != STREAM_SAMPLE_RATE or fmt.channels != 1):
                    raise client.VoicefinderError(
                        f"Voicefinder returned {fmt.sample_rate} Hz / {fmt.channels} ch audio; expected "
                        f"{STREAM_SAMPLE_RATE} Hz mono")
                if pcm:
                    yield pcm
        parser.finish()


def _output(requested: Any, output_path: str) -> tuple[str, Path]:
    """The API format for this call and the path that carries its real extension."""
    path = Path(output_path)
    wanted = _SUFFIX_FORMATS.get(path.suffix.lower())
    if wanted is None:
        wanted = requested.strip().lower() if isinstance(requested, str) else "mp3"
    api_format, suffix = _FORMATS.get(wanted, _FORMATS["mp3"])
    return api_format, path.with_suffix(suffix)


def _write(path: Path, audio: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.part")
    with open(temp, "wb") as handle:
        handle.write(audio)
    os.replace(temp, path)


def _voice_entry(voice: dict[str, Any]) -> dict[str, Any] | None:
    voice_id = voice.get("voice_id")
    if not isinstance(voice_id, str) or not voice_id:
        return None
    labels = voice.get("labels") if isinstance(voice.get("labels"), dict) else {}
    languages = [lang for lang in voice.get("languages") or [] if isinstance(lang, str)]
    accent = labels.get("accent")
    name = voice.get("name") or voice_id
    language = voice.get("language")
    display = f"{name} — {language}" if language else str(name)
    if accent:
        display += f" ({accent})"
    entry = {"id": voice_id, "display": display}
    if languages:
        entry["language"] = languages[0]
    if voice.get("gender"):
        entry["gender"] = voice["gender"]
    if voice.get("preview_url"):
        entry["preview_url"] = voice["preview_url"]
    return entry
