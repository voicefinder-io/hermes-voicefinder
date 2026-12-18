"""HTTP calls to the Voicefinder API (httpx ships with Hermes core)."""

from __future__ import annotations

import ipaddress
import json
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import quote, urlsplit

from .version import __version__

DEFAULT_BASE_URL = "https://api.voicefinder.io/v1"
USER_AGENT = f"hermes-voicefinder/{__version__}"
# The API renders and marks the whole text before it sends the first byte.
READ_TIMEOUT = 120.0
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_ERROR_BYTES = 16 * 1024
VOICES_PAGE_SIZE = 100
VOICES_MAX_PAGES = 20


class VoicefinderError(RuntimeError):
    """An API failure with its HTTP status, error code and request id; never the key."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None,
                 request_id: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.request_id = request_id


def normalize_base_url(value: Any) -> str:
    """https, or http only on a loopback host (local testing)."""
    text = value.strip().rstrip("/") if isinstance(value, str) else ""
    if not text:
        return DEFAULT_BASE_URL
    parts = urlsplit(text)
    host = parts.hostname or ""
    if parts.scheme == "https" and host:
        return text
    if parts.scheme == "http" and _is_loopback(host):
        return text
    raise ValueError("Voicefinder base_url must be https (http only on localhost).")


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _headers(api_key: str, accept: str) -> dict[str, str]:
    return {"xi-api-key": api_key, "Accept": accept, "User-Agent": USER_AGENT}


def _timeout():
    import httpx

    return httpx.Timeout(10.0, read=READ_TIMEOUT)


def _redact(text: str, api_key: str) -> str:
    return text.replace(api_key, "[redacted]") if api_key else text


def _raise_for_status(response, body: bytes, context: str, api_key: str) -> None:
    status = response.status_code
    if 200 <= status < 300:
        return
    detail = ""
    code = None
    request_id = response.headers.get("request-id") or response.headers.get("x-request-id")
    try:
        data = json.loads(body.decode("utf-8", "replace"))
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        info = data.get("detail") if isinstance(data.get("detail"), dict) else {}
        detail = str(error.get("message") or info.get("message") or "")
        code = info.get("code") if isinstance(info.get("code"), str) else None
        request_id = info.get("request_id") or request_id
    except (ValueError, AttributeError):
        detail = body[:300].decode("utf-8", "replace")
    message = f"{context} (HTTP {status}{', ' + code if code else ''})"
    if detail:
        message += f": {detail}"
    if request_id:
        message += f" [request id {request_id}]"
    raise VoicefinderError(_redact(message, api_key), status=status, code=code, request_id=request_id)


def _check_audio(response, api_key: str) -> None:
    kind = (response.headers.get("content-type") or "").lower()
    if kind and not kind.startswith(("audio/", "application/octet-stream")):
        raise VoicefinderError(_redact(f"Voicefinder TTS API error: expected audio, got {kind}", api_key),
                               status=response.status_code)


def build_body(text: str, options: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {"text": text, "model_id": options.get("model") or "voyager-1"}
    if options.get("language"):
        body["language"] = options["language"]
    if options.get("speed") is not None:
        body["voice_settings"] = {"speed": options["speed"]}
    if options.get("style_id"):
        body["style_id"] = options["style_id"]
    if options.get("emotion_intensity") is not None:
        body["emotion_intensity"] = options["emotion_intensity"]
    if options.get("instruct"):
        body["instruct"] = options["instruct"]
    return body


@contextmanager
def open_speech(*, api_key: str, base_url: str, voice_id: str, output_format: str,
                body: dict[str, Any]) -> Iterator[Any]:
    """POST /v1/text-to-speech/{voice_id}/stream; yields the open, successful audio response."""
    import httpx

    url = f"{base_url}/text-to-speech/{quote(voice_id, safe='')}/stream"
    headers = _headers(api_key, "audio/*")
    try:
        with httpx.Client(timeout=_timeout(), follow_redirects=False) as client:
            with client.stream("POST", url, params={"output_format": output_format},
                               headers=headers, json=body) as response:
                if response.status_code != 200:
                    _raise_for_status(response, _read_capped(response, MAX_ERROR_BYTES), "Voicefinder TTS API error",
                                      api_key)
                _check_audio(response, api_key)
                yield response
    except httpx.TimeoutException:
        raise VoicefinderError("Voicefinder TTS API timed out") from None
    except httpx.TransportError as exc:
        raise VoicefinderError(_redact(f"Could not reach the Voicefinder API: {type(exc).__name__}", api_key)) from None


def _read_capped(response, limit: int) -> bytes:
    out = bytearray()
    for chunk in response.iter_bytes():
        out.extend(chunk)
        if len(out) > limit:
            break
    return bytes(out[:limit])


def synthesize(*, api_key: str, base_url: str, voice_id: str, output_format: str,
               body: dict[str, Any]) -> bytes:
    with open_speech(api_key=api_key, base_url=base_url, voice_id=voice_id, output_format=output_format,
                     body=body) as response:
        audio = bytearray()
        for chunk in response.iter_bytes():
            audio.extend(chunk)
            if len(audio) > MAX_AUDIO_BYTES:
                raise VoicefinderError(f"Voicefinder audio exceeds {MAX_AUDIO_BYTES} bytes")
    if not audio:
        raise VoicefinderError("Voicefinder TTS API returned no audio")
    return bytes(audio)


def list_voices(*, api_key: str, base_url: str, language: str | None = None) -> list[dict[str, Any]]:
    """Every voice of the catalogue (free), following ``next_page_token``."""
    import httpx

    params: dict[str, Any] = {"page_size": VOICES_PAGE_SIZE}
    if language:
        params["language"] = language
    voices: list[dict[str, Any]] = []
    with httpx.Client(timeout=_timeout(), follow_redirects=False) as client:
        for _ in range(VOICES_MAX_PAGES):
            response = client.get(f"{base_url}/voices", params=params,
                                  headers=_headers(api_key, "application/json"))
            _raise_for_status(response, response.content[:MAX_ERROR_BYTES], "Voicefinder voices API error",
                              api_key)
            data = response.json()
            voices.extend(v for v in data.get("voices") or [] if isinstance(v, dict))
            token = data.get("next_page_token")
            if not data.get("has_more") or not token:
                break
            params["next_page_token"] = token
    return voices
